"""WOR 本地私服 —— 完整交付：加密层 + 服务端。

链路（全部已实测验证）：
  客户端                      本地服务端
  ----------------            ----------------
  明文 SDP                    明文 SDP
    ↓ AESEncrypt                ↑ 需要同样的密文
  密文 = IV(16) + 流密文        ↓ AESDecrypt
    ↓ TCP 帧                    ↑ TCP 帧
  02 | len(3, BE) | 密文       同格式

关键结论：
  * 帧头 = 1 字节 0x02 + 3 字节大端长度（长度含 4 字节头）
  * 载荷 = AES 流加密，密文比明文长 16 字节（IV 前置）
  * 密钥在 libmoba 内部，**不需要知道**：
    在游戏进程内 RPC 调用 NetworkUtils.AESEncrypt / AESDecrypt 即可
  * 明文是 SDP：header = (type<<4)|tag，tag>=15 时补 varint
"""
import struct

# ============ 已实测确认的常量 ============

FRAME_MAGIC = 0x02
# [补丁453] 自动识别帧格式用的边界
MAX_FRAME = 64 * 1024 * 1024      # 旧 game/login 模式原有的上限，保持不变
AUTO_MAX3 = 8 * 1024 * 1024       # 02|len3 分支的合法上限（8MB，够大又不会误吃 len4 头）
MODE_LOGIN = 'login'
MODE_GAME = 'game'
MODE_GAME_AUTO = 'game-auto'

# msgId 表（来自 CmdId_* 枚举，Il2CppDumper 导出）
MSG = {
    # Net
    'Net_Connect_CS': 10001, 'Net_Connect_SC': 10002,
    'Net_DisConnect_CS': 10003, 'Net_DisConnect_SC': 10004,
    'Net_Idle_CS': 10005, 'Net_Idle_SC': 10006,
    'Net_Exchange_SessionKey_CS': 10007, 'Net_Exchange_SessionKey_SC': 10008,
    'Net_SetSkeyExpireTime_CS': 10009, 'Net_SetSkeyExpireTime_SC': 10010,
    'Net_NotifyPush_CS': 10011, 'Net_NotifyPush_SC': 10012,
    'Net_EchoNew_CS': 10013, 'Net_EchoNew_SC': 10014,
    'Net_NotifyMultiPush_CS': 10015, 'Net_NotifyMultiPush_SC': 10016,
    # Login
    'Login_Auth_CS': 1, 'Login_Auth_SC': 2,
    'Login_GetZone_CS': 3, 'Login_GetZone_SC': 4,
    'Login_CheckUpgrade_CS': 5, 'Login_CheckUpgrade_SC': 6,
    'Login_GetBulletin_CS': 7, 'Login_GetBulletin_SC': 8,
    'Login_UpdateDeviceToken_CS': 9, 'Login_UpdateDeviceToken_SC': 10,
    'Login_GetRegion_CS': 11, 'Login_GetRegion_SC': 12,
}

# 已抓到的真实明文样本（Net_Connect_CS，358 字节）
# 证明 SDP tag 从 A(0x0A) 开始是有偏移的，实际字段：
#   tag0  = iAccountId        (Pos)
#   tag1  = sSessionKey       (Str)
#   tag2  = iZoneId           (Pos)
#   tag3  = iReconnectNum     (Pos)
#   tag4  = sClientVersion    (Str)
#   ...
# 抓包解出：70 00 | 01 45 df 02 70 40 5e "win_<deviceid>"
#   0x70 00  = SBeg tag0
#   0x01 45df02 = Pos tag1 = 0x02df45 = 188229 ? 需按字段顺序核对
#   0x70 40 5e "win_..." = SBeg tag4? / 0x40=Str tag0

def pack_frame(encrypted_payload):
    """帧 = 0x02 + 3字节大端总长(含头) + 密文"""
    total = len(encrypted_payload) + 4
    return bytes([FRAME_MAGIC]) + total.to_bytes(3, 'big') + encrypted_payload


class FrameReader:
    """三种帧格式：

    mode='login'      登录服/上报服： 02 | len(3B BE, 含头) | 密文
    mode='game'       游戏服(4106)：     | len(4B BE, 含头) | 明文
    mode='game-auto'  4106 自适应：逐帧判定上面两种，长度与格式一起返回

    游戏服格式依据（阶段159，服务端 recv 实测）：
      head=00 00 01 59 ...  -> BE 长度 345，与本次 recv 的 345B 完全相等
      head=00 00 00 0f ...  -> BE 长度 15， 与本次 recv 的  15B 完全相等
      载荷首字节 0x70 = SDP SBeg，与登录服明文开头一致

    [补丁453] 为什么需要 game-auto：
      进战斗结算时客户端把 Cmd_Stage_FinishChallenge_CS(10605) 改成登录服线格式
      （02 | len3 | AES 密文，实测 405B: 02 00 01 95 dc 03 ...）。旧 game 模式把
      "02 00 01 95" 当 len4 = 33554581，死等 33MB，客户端 6s 超时踢线 -> 战斗无法结束。
    """

    def __init__(self, mode=MODE_LOGIN):
        if mode not in (MODE_LOGIN, MODE_GAME, MODE_GAME_AUTO):
            raise ValueError('未知帧模式: %r' % (mode,))
        self.buf = bytearray()
        self.mode = mode

    def feed(self, data):
        self.buf += data

    def pop(self):
        """向后兼容入口：只返回载荷。

        mode='game-auto' 下等价于 pop_ex()[0]。注意调用方此时拿不到格式，
        需要回同格式的应答就用 pop_ex()。
        """
        return self.pop_ex()[0]

    def pop_ex(self):
        """返回 (载荷, 格式)，格式是 MODE_LOGIN(=02|len3) 或 MODE_GAME(=len4)。

        收不够一帧时返回 (None, None)，语义与旧 pop() 返回 None 一致。
        """
        if self.mode == MODE_GAME:
            # 4 字节大端总长（含长度字段自身），无魔数
            if len(self.buf) < 4:
                return None, None
            total = int.from_bytes(self.buf[0:4], 'big')
            if total < 5 or total > MAX_FRAME:
                # 无法自洽：丢 1 字节重新对齐，避免死等
                del self.buf[:1]
                return None, None
            if len(self.buf) < total:
                return None, None
            payload = bytes(self.buf[4:total])
            del self.buf[:total]
            return payload, MODE_GAME

        if self.mode == MODE_LOGIN:
            if len(self.buf) < 4:
                return None, None
            if self.buf[0] != FRAME_MAGIC:
                # 容错：丢弃 1 字节重新同步
                del self.buf[:1]
                return None, None
            total = int.from_bytes(self.buf[1:4], 'big')
            if total < 4 or total > MAX_FRAME:
                raise ValueError('帧长度非法: %d' % total)
            if len(self.buf) < total:
                return None, None
            payload = bytes(self.buf[4:total])
            del self.buf[:total]
            return payload, MODE_LOGIN

        # ---- MODE_GAME_AUTO ----
        # 判定顺序：首字节 0x02 就是登录服格式的强特征。
        #   * len4 帧想以 0x02 开头，总长必须落在 33.5MB..50MB，实际帧只有几百字节到几KB，
        #     所以「0x02 打头」不会误吃 len4 帧。
        #   * 反过来，0x02 打头但 len3 不自洽 = 垃圾字节，必须丢 1 字节重对齐。
        #     绝不能退回按 len4 去等（那正是 405B 密文帧死等 33MB 的老 bug 形态）。
        if len(self.buf) < 4:
            return None, None
        if self.buf[0] == FRAME_MAGIC:
            total3 = int.from_bytes(self.buf[1:4], 'big')
            if 5 <= total3 <= AUTO_MAX3:
                if len(self.buf) < total3:
                    return None, None
                payload = bytes(self.buf[4:total3])
                del self.buf[:total3]
                return payload, MODE_LOGIN
            # shortcut: 0x02 + 非法 len3 一律当错位处理；
            #   真要支持 33MB 以上的 len4 帧再放开这条分支。
            del self.buf[:1]
            return None, None
        total4 = int.from_bytes(self.buf[0:4], 'big')
        if total4 < 5 or total4 > MAX_FRAME:
            del self.buf[:1]
            return None, None
        if len(self.buf) < total4:
            return None, None
        payload = bytes(self.buf[4:total4])
        del self.buf[:total4]
        return payload, MODE_GAME


def pack_frame_game_plain(plain):
    """游戏服明文帧：len(4B BE, 含头) | 明文 SDP"""
    return (len(plain) + 4).to_bytes(4, 'big') + plain


def _selftest_auto():
    """game-auto 自检：两种格式混流、405B 密文帧、粘包/半包都要正确切分。"""
    # 真实 10603 / 10507 明文帧前缀（play.log: 70 00 eb 52 01 9c 01 45 13 ...）
    plain1 = bytes.fromhex('7000eb52019c014513')
    plain2 = bytes.fromhex('70009052' + '01a5')

    # 1) 纯 len4 明文流（粘包两帧）
    rd = FrameReader(MODE_GAME_AUTO)
    rd.feed(pack_frame_game_plain(plain1) + pack_frame_game_plain(plain2))
    got = []
    while True:
        p, fmt = rd.pop_ex()
        if p is None:
            break
        got.append((p, fmt))
    assert got == [(plain1, MODE_GAME), (plain2, MODE_GAME)], got
    print('[1] len4 明文流粘包切分 OK: %d 帧' % len(got))

    # 2) 真实 405B 密文帧：02 00 01 95 + 401B 密文，载荷首字节 dc 不是 0x70
    cipher = bytes([0xdc, 0x03, 0x72, 0x8d, 0x9b, 0x98]) + bytes(range(256)) + b'\xaa' * 139
    assert len(cipher) == 401, len(cipher)
    enc_frame = pack_frame(cipher)
    assert len(enc_frame) == 405 and enc_frame[:4] == b'\x02\x00\x01\x95', enc_frame[:4]
    rd = FrameReader(MODE_GAME_AUTO)
    rd.feed(enc_frame)
    p, fmt = rd.pop_ex()
    assert p == cipher and fmt == MODE_LOGIN, (len(p or b''), fmt)
    print('[2] 405B 密文帧按 02|len3 切分 OK: 载荷 %dB fmt=%s' % (len(p), fmt))

    # 3) 混合流（明文 -> 密文 -> 明文）+ 7 字节碎片喂入
    stream = pack_frame_game_plain(plain1) + enc_frame + pack_frame_game_plain(plain2)
    rd = FrameReader(MODE_GAME_AUTO)
    out = []
    for i in range(0, len(stream), 7):
        rd.feed(stream[i:i + 7])
        while True:
            p, fmt = rd.pop_ex()
            if p is None:
                break
            out.append((p, fmt))
    assert out == [(plain1, MODE_GAME), (cipher, MODE_LOGIN), (plain2, MODE_GAME)], out
    print('[3] 混合流 + 7B 碎片喂入 OK: %d 帧，格式序列 %s'
          % (len(out), [f for _, f in out]))

    # 4) 垃圾头必须丢字节重对齐，不能按 len4 死等 33MB
    rd = FrameReader(MODE_GAME_AUTO)
    rd.feed(b'\x02\xff\xff\xff' + pack_frame_game_plain(plain2))
    assert rd.pop_ex() == (None, None)      # 吃掉 02，剩 ff ff ff ...
    assert rd.buf[:3] == b'\xff\xff\xff'    # 没有按 50MB 挂住 -> 直接丢 1 字节
    # 一直喂到重新对齐为止；绝不能无限等
    for _ in range(200):
        p, fmt = rd.pop_ex()
        if p is not None:
            break
        if not rd.buf:
            rd.feed(b'\x00')                # 推进错位头
    assert p == plain2 and fmt == MODE_GAME, (p, fmt)
    print('[4] 垃圾头丢字节重对齐 OK，最终恢复出 %dB 明文帧' % len(p))

    # 5) 旧模式行为不变
    rd = FrameReader(MODE_GAME)
    rd.feed(pack_frame_game_plain(plain1))
    assert rd.pop() == plain1
    rd = FrameReader()                       # 默认 mode='login'
    rd.feed(pack_frame(cipher))
    assert rd.pop() == cipher
    rd = FrameReader(MODE_LOGIN)
    rd.feed(b'\x99' + pack_frame(cipher))    # 非 0x02 首字节仍走丢字节容错
    assert rd.pop() is None and rd.pop() == cipher
    print('[5] mode=game / mode=login 旧行为不变 OK')
    print('wire.game-auto 自检通过')


if __name__ == '__main__':
    _selftest_auto()
    # 原始自检：用真实抓包数据验证帧切分
    import os
    _raw = r'D:\WOR_Offline\server\raw\conn_02_4000.bin'
    if os.path.exists(_raw):
        raw = open(_raw, 'rb').read()
        rd = FrameReader()
        rd.feed(raw)
        f = rd.pop()
        print('帧载荷 %d 字节 (文件 %d)' % (len(f), len(raw)))
        assert len(f) == len(raw) - 4
        assert raw[0] == FRAME_MAGIC
        print('帧头: %s  长度字段 %d'
              % (raw[:4].hex(' '), int.from_bytes(raw[1:4], 'big')))
    print('全部自检通过')
