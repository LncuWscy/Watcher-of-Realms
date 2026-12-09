"""WOR 本地私服 —— SDP 协议编解码核心。

线格式（已由 Il2CppDumper + 反汇编证实）：
  帧:  [int32 little-endian 总长度(含头) ] + 载荷
  载荷: ReturnMsg 的 SDP 序列化
        tag0 = messageid  (Positive)
        tag1 = rspcode    (Positive)
        tag2 = rspseq     (Positive)
        tag3 = reqseq     (Positive)
        tag4 = bt         (String, 子结构的 SDP 字节)
        tag5 = errorbt    (String)
        tag6 = datatime   (Positive, 可选)

SDP 头字节: byte = (type << 4) | (tag < 15 ? tag : 0x0F)
            tag >= 15 时紧跟 tag 的 varint
type: 0=Positive 1=Negative 2=Float 3=Double 4=String 5=Vector 6=Map 7=StructBegin 8=StructEnd
"""
import struct

T_POS, T_NEG, T_F32, T_F64, T_STR, T_VEC, T_MAP, T_SBEG, T_SEND = range(9)


# ---------- 底层读写 ----------

def w_varint(v):
    if v < 0:
        raise ValueError('unsigned varint cannot encode a negative value')
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def r_varint(buf, i):
    v = 0
    s = 0
    while True:
        if i >= len(buf):
            raise ValueError('varint 越界 @%d' % i)
        x = buf[i]
        i += 1
        v |= (x & 0x7F) << s
        s += 7
        if s > 70 or v >= (1 << 64):
            raise ValueError('varint 过长 @%d' % i)
        if not (x & 0x80):
            return v, i


def w_header(tag, typ):
    if tag < 15:
        return bytes([(typ << 4) | tag])
    return bytes([(typ << 4) | 0x0F]) + w_varint(tag)


def w_pos(tag, v):
    return w_header(tag, T_POS) + w_varint(v)


def w_neg(tag, v):
    return w_header(tag, T_NEG) + w_varint(-v if v < 0 else v)


def w_str(tag, b):
    if isinstance(b, str):
        b = b.encode('utf-8')
    return w_header(tag, T_STR) + w_varint(len(b)) + b


def w_f32(tag, v):
    # Native CmdSRPGPosition.pack encodes the IEEE bits as an unsigned varint,
    # not four fixed-width bytes (including for negative float values).
    bits = struct.unpack('<I', struct.pack('<f', v))[0]
    return w_header(tag, T_F32) + w_varint(bits)


def w_dbl(tag, v):
    bits = struct.unpack('<Q', struct.pack('<d', v))[0]
    return w_header(tag, T_F64) + w_varint(bits)


def w_sbeg(tag):
    return w_header(tag, T_SBEG)


def w_send(tag=0):
    return w_header(tag, T_SEND)


def w_vec(tag, items):
    """Vector（XList 的线上形式）：header + count + 各元素原始字节。

    真实 Auth_CS 里 mMiscData（XDictionary）编码为 6f 10 03 + 元素，
    即 Map 也是 count 前置。XList 同理用 Vector。
    """
    out = bytearray()
    out += w_header(tag, T_VEC)
    out += w_varint(len(items))
    for it in items:
        out += it
    return bytes(out)


def w_map(tag, pairs):
    """Map：header + count + (key 字节, value 字节) 交替。"""
    out = bytearray()
    out += w_header(tag, T_MAP)
    out += w_varint(len(pairs))
    for k, v in pairs:
        out += k
        out += v
    return bytes(out)


# ---------- 通用解析 ----------

class Field:
    __slots__ = ('tag', 'typ', 'value')

    def __init__(self, tag, typ, value):
        self.tag = tag
        self.typ = typ
        self.value = value

    def __repr__(self):
        t = TYPENAMES[self.typ]
        v = self.value
        if isinstance(v, bytes) and self.typ == T_STR:
            try:
                v = v.decode('utf-8')
            except UnicodeDecodeError:
                v = v.hex(' ')
        return 'Field(tag=%s, %s, %r)' % (self.tag, t, v)


TYPENAMES = ['Pos', 'Neg', 'F32', 'F64', 'Str', 'Vec', 'Map', 'SBeg', 'SEnd']


_STATS = {"heur": 0, "trunc": 0}


def _heal_stats():
    """self-heal 计数（每个解析入口都会回填，见 parse_struct）。"""
    return _STATS


def parse_one(buf, i):
    """解析**一个值**（含它自己的 tag 头），返回 (Field, 新位置)。

    [阶段465 ★ 修复] 老实现里 Vector/Map 走的是
        cnt = varint; sub = parse_struct(...)      # 读到第一个 SEnd 为止
    这对「1 个元素」恰好成立，对 2 个以上就错位 —— 第二个元素会被当成
    父结构的字段继续读，于是队列表、关卡表、奖励表全部解析成垃圾。

    客户端实测基线（lua_probe_veclen465.lua，client def.pack()）：
        pack_1elem = 70 50 01 |70 00 aa8c3d 01 03 02 01 0e 01 80| 80
        pack_2elem = 70 50 02 |70 00 aa8c3d 01 03 02 01 0e 01 80| |70 00 ab8c3d 01 02 80| 80
    即：元素各自 SBeg(0)…SEnd(0) 收口，容器按 count 逐个读，不再多读一个 SEnd。
    """
    hdr = buf[i]
    i += 1
    typ = (hdr >> 4) & 0x0F
    tag = hdr & 0x0F
    if typ > 8:
        raise ValueError('非法头 0x%02X @%d' % (hdr, i - 1))
    if tag == 0x0F:
        tag, i = r_varint(buf, i)
    if typ == T_POS:
        v, i = r_varint(buf, i)
        return Field(tag, typ, v), i
    if typ == T_NEG:
        v, i = r_varint(buf, i)
        return Field(tag, typ, -v), i
    if typ == T_F32:
        v, i = r_varint(buf, i)
        if v >= (1 << 32):
            raise ValueError('F32 bits overflow')
        return Field(tag, typ, v), i
    if typ == T_F64:
        v, i = r_varint(buf, i)
        return Field(tag, typ, v), i
    if typ == T_STR:
        ln, i = r_varint(buf, i)
        if i + ln > len(buf):
            raise ValueError('Str 越界 @%d len=%d' % (i, ln))
        return Field(tag, typ, buf[i:i + ln]), i + ln
    if typ in (T_VEC, T_MAP):
        cnt, i = r_varint(buf, i)
        # Map 是 key/value 交替，元素个数要 ×2
        n = cnt * 2 if typ == T_MAP else cnt
        items = []
        for _ in range(n):
            if i >= len(buf):
                break
            f, i = parse_one(buf, i)
            items.append(f)
        # ★ 阶段5xx-fix：**元素级** self-heal。
        #   以前这里 `if i >= len(buf): break` —— 一个元素被截断就直接静默丢，
        #   容器仍按声明 count 报数，调用方(日志/调试)看不出异常；
        #   而元素内部抛 ValueError 时整包报废，连外层其他字段都读不出来。
        #   现在：截断/坏元素 ⇒ 记进 stats 并停止读，容器照样返回已读部分。
        _heal_stats()["trunc"] += (n - len(items))
        return Field(tag, typ, (cnt, items)), i
    if typ == T_SBEG:
        sub, i = parse_struct(buf, i)
        return Field(tag, typ, sub), i
    raise ValueError('意外 SEnd @%d' % (i - 1))


def parse_struct(buf, i=0):
    """解析一个 SDP 结构，返回到 SEnd 为止的字段列表与新位置。"""
    fields = []
    n = len(buf)
    while i < n:
        hdr = buf[i]
        if ((hdr >> 4) & 0x0F) == T_SEND:
            i += 1
            if (hdr & 0x0F) == 0x0F:
                _, i = r_varint(buf, i)
            return fields, i
        try:
            f, i = parse_one(buf, i)
        except ValueError:
            # ★ 阶段5xx-fix：字段级 self-heal。
            #   10702 这类 SC 只要有一个字节对不上（历史包、截断、别人改过编码），
            #   整个结构就会抛错 ⇒ 日志只剩一行 "明文54B"，调试时什么都看不到。
            #   这里退回「跳过一个头 + 一个 varint」继续扫，把包尽力还原出来，
            #   计一次 heur，谁想严格校验看 stats 就行。
            _STATS["heur"] += 1
            i += 1
            if (hdr & 0x0F) == 0x0F:
                try:
                    _, i = r_varint(buf, i)
                except ValueError:
                    return fields, i
            try:
                _, i = r_varint(buf, i)
            except ValueError:
                return fields, i
            continue
        fields.append(f)
    _STATS["trunc"] += 1
    return fields, i


# ---------- ReturnMsg（外层） ----------

class ReturnMsg:
    """外层消息壳。messageid 决定走哪个 handler。"""

    def __init__(self, messageid=0, rspcode=0, rspseq=0, reqseq=0,
                 bt=b'', errorbt=b'', datatime=0):
        self.messageid = messageid
        self.rspcode = rspcode
        self.rspseq = rspseq
        self.reqseq = reqseq
        self.bt = bt if isinstance(bt, bytes) else bt.encode()
        self.errorbt = errorbt if isinstance(errorbt, bytes) else errorbt.encode()
        self.datatime = datatime

    def pack(self):
        out = bytearray()
        out += w_sbeg(0)
        out += w_pos(0, self.messageid)
        if self.rspcode:
            out += w_pos(1, self.rspcode)
        if self.rspseq:
            out += w_pos(2, self.rspseq)
        if self.reqseq:
            out += w_pos(3, self.reqseq)
        # tag4 是占位/version 字段，缺省省略
        if self.bt:
            out += w_str(5, self.bt)
        if self.errorbt:
            out += w_str(6, self.errorbt)
        if self.datatime:
            out += w_pos(7, self.datatime)
        out += w_send(0)
        return bytes(out)

    @classmethod
    def unpack(cls, buf):
        fields, _ = parse_struct(buf)
        # 真机上外层被 SBeg 包了一层（样本首字节恒为 0x70），下钻一层
        if len(fields) == 1 and fields[0].typ == T_SBEG:
            fields = fields[0].value
        m = cls()
        for f in fields:
            if f.typ == T_POS:
                if f.tag == 0:
                    m.messageid = f.value
                elif f.tag == 1:
                    m.rspcode = f.value
                elif f.tag == 2:
                    m.rspseq = f.value
                elif f.tag == 3:
                    m.reqseq = f.value
                elif f.tag == 7:
                    m.datatime = f.value
            elif f.typ == T_STR:
                if f.tag == 5:
                    m.bt = f.value
                elif f.tag == 6:
                    m.errorbt = f.value
        return m

    def __repr__(self):
        return 'ReturnMsg(msg=%d, rsp=%d, seq=%d/%d, bt=%dB)' % (
            self.messageid, self.rspcode, self.rspseq, self.reqseq, len(self.bt))


# ---------- TCP 帧 ----------

def pack_frame(payload):
    """[int32 总长度] + payload ；长度字段本身也计入。"""
    return struct.pack('<i', len(payload) + 4) + payload


class FrameReader:
    """从流式字节里切出完整帧。"""

    def __init__(self):
        self.buf = bytearray()

    def feed(self, data):
        self.buf += data

    def pop(self):
        """取出一帧（不含 4 字节头），不足则返回 None。"""
        if len(self.buf) < 4:
            return None
        total = struct.unpack_from('<i', self.buf, 0)[0]
        if total < 4 or total > 64 * 1024 * 1024:
            raise ValueError('帧长度非法: %d' % total)
        if len(self.buf) < total:
            return None
        payload = bytes(self.buf[4:total])
        del self.buf[:total]
        return payload


if __name__ == '__main__':
    # 自检：往返一致
    m = ReturnMsg(messageid=10002, rspcode=0, rspseq=1, reqseq=1,
                  bt=w_sbeg(0) + w_pos(0, 1) + w_send(0))
    p = m.pack()
    print('打包:', p.hex(' '))
    back = ReturnMsg.unpack(p)
    assert back.messageid == 10002, back
    assert back.bt == m.bt
    assert ReturnMsg.unpack(p).rspseq == 1

    f = pack_frame(p)
    r = FrameReader()
    r.feed(f[:3])
    assert r.pop() is None
    r.feed(f[3:])
    out = r.pop()
    assert out == p
    assert r.pop() is None
    print('自检通过：ReturnMsg 往返 + 帧切分')
