# -*- coding: utf-8 -*-
"""引导进度（mGuide）的编解码 —— 阶段471。

【为什么之前每次进游戏都重播剧情】
  客户端每次登录都会发 Cmd_Role_UpdateGuide_CS(10103) 上报「哪些引导已完成」，
  并期望 Cmd_Role_Init_SC(10102) 的 mGuide(tag 66) 把这份进度原样发回去。
  服务端旧行为：
    · 10103 走默认分支回了一个空 SC（10104）—— 上报被丢弃
    · 10102 的 mGuide 因为 include_empty_structs=False 被整条省略 —— 从不下发
  于是客户端每次都认为引导一条都没做过，同一段剧情每局重播。

【线上结构（_docs/proto2.json + play.log 实测字节手解）】
  ReturnMsg{ tag0=msgid, tag1=seq, tag5=bt(Str) }
  bt = Cmd_Role_UpdateGuide_CS{ tag0 = mGuide }
  mGuide 是 map：60 |count| ( key:Pos , value:SBeg...SEnd ) ...
  CmdGuide = { iMissionOrLevel@1, iVersion@2, iStep@3, mInfo@4 }

  实测两条（play.log 10.202s / 11.524s），逐字节手解结果：
    70 60 02 | 00 27 | 70 80 | 00 13 | 70 64 01 00 6f 00 00
    SBeg(0)   map    cnt=2  key39  空结构  key19   SBeg  mInfo[111,0]
    => {39: {}, 19: {mInfo: {111: 0}}}
    => {39: {}, 19: {mInfo: {46: 0}}}   （11.524s 那条）

  两个易错点（第一版都踩了）：
    ① map 头的 tag 是 **0**（0x60），不是 2。
      0x60 = (T_MAP << 4) | 0；第一版把它读成 62 是因为把 count 的 0x02 当成了 tag。
    ② key 19 的值里**没有 iStep**，只有一个 mInfo(tag4) 的 map，
       key 是引导内部 id，value 是 step * 10000 + version，不能丢掉 value。

【自检】python guide_store.py
"""
import sys

sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, r"D:\WOR_Offline\server")

from sdp import (T_MAP, T_POS, T_SBEG, T_SEND, T_STR, parse_one, parse_struct,
                 r_varint, w_header, w_pos, w_sbeg, w_send, w_varint)

# CmdGuide 的字段 tag（proto2.json + 实测字节双向确认）
F_MISSION = 1
F_VERSION = 2
F_STEP = 3
F_INFO = 4

MAP_TAG = 0          # 实测：bt 内 mGuide 容器 tag=0（0x60 = T_MAP<<4 | 0）


# ---------------------------------------------------------------- 解码
def parse_bt(bt):
    """把 Cmd_Role_UpdateGuide_CS 的字节解成 {key: {字段名: 值}}。

    容错优先：任何一处不符预期就返回已解出的部分，绝不抛异常打断登录。
    """
    out = {}
    try:
        i = 0
        n = len(bt)
        while i < n:
            hdr = bt[i]
            typ = (hdr >> 4) & 0x0F
            tag = hdr & 0x0F
            i += 1
            if tag == 0x0F:
                tag, i = r_varint(bt, i)
            if typ == T_SEND or typ == T_SBEG:
                # 顶层空壳：SBeg(0) 直接穿过，SEnd 直接跳过
                continue
            if typ != T_MAP:
                _, i = parse_one(bt, i - 1)
                continue
            cnt, i = r_varint(bt, i)
            for _ in range(cnt):
                khdr = bt[i]
                i += 1
                if (khdr >> 4) & 0x0F != T_POS:
                    return out
                k, i = r_varint(bt, i)
                vhdr = bt[i]
                i += 1
                if (vhdr >> 4) & 0x0F != T_SBEG:
                    _, i = parse_one(bt, i - 1)
                    out[int(k)] = {}
                    continue
                body, i = parse_struct(bt, i)
                out[int(k)] = _fields(body)
            break
    except Exception:
        pass
    return out


def _fields(field_list):
    d = {}
    for f in field_list:
        if f.tag == F_MISSION and isinstance(f.value, int):
            d["iMissionOrLevel"] = int(f.value)
        elif f.tag == F_VERSION and isinstance(f.value, int):
            d["iVersion"] = int(f.value)
        elif f.tag == F_STEP and isinstance(f.value, int):
            d["iStep"] = int(f.value)
        elif f.tag == F_INFO:
            d["mInfo"] = _info(f)
    return d


def _info(f):
    """Preserve map<int,int>: value = step * 10000 + version, including zero."""
    v = f.value
    if isinstance(v, tuple) and len(v) == 2:
        cnt, items = v
        return {int(items[idx].value): int(items[idx + 1].value)
                for idx in range(0, min(len(items) - 1, cnt * 2), 2)
                if isinstance(items[idx].value, int)
                and isinstance(items[idx + 1].value, int)}
    return {}


def info_map(info):
    """Read current maps and legacy key-only lists without inventing progress."""
    if isinstance(info, dict):
        pairs = info.items()
    elif isinstance(info, list):
        pairs = ((key, 0) for key in info)
    else:
        return {}
    result = {}
    for key, value in pairs:
        try:
            key, value = int(key), int(value)
        except (TypeError, ValueError):
            continue
        if key >= 0 and value >= 0:
            result[key] = value
    return result


# ---------------------------------------------------------------- 编码
def build_bt(entries):
    """{key: {字段名: 值}} -> Cmd_Role_UpdateGuide_CS 字节。

    目标：与客户端自己 def.pack() 出来的字节**结构一致**，
    这样客户端 Unpack 时走的是同一条已验证的路径。
    空表返回 70 80（与客户端 def.new():pack 一致）。
    """
    if not entries:
        return w_sbeg(0) + w_send(0)

    pairs = []
    # 顺序不排序：客户端按自己的顺序发（39 在前、19 在后），
    # 回原序才和它自己 pack 出来的字节一致。
    for index, key in enumerate(entries):
        v = entries[key] or {}
        body = bytearray()
        if v.get("iMissionOrLevel"):
            body += w_pos(F_MISSION, int(v["iMissionOrLevel"]))
        if v.get("iVersion"):
            body += w_pos(F_VERSION, int(v["iVersion"]))
        if v.get("iStep"):
            body += w_pos(F_STEP, int(v["iStep"]))
        info = v.get("mInfo")
        if info:
            body += _info_bytes(info)
            if index < len(entries) - 1:
                body += w_send(0)
        else:
            # 空结构必须自带 SEnd(0)：客户端 key39 是 `70 80`。
            body += w_send(0)
        pairs.append(w_pos(0, int(key)) + w_sbeg(0) + bytes(body))
    # Only the final mInfo-bearing value can elide its closing SEnd.
    # Intermediate values must close before the next key.

    out = bytearray()
    out += w_sbeg(0)
    out += w_header(MAP_TAG, T_MAP) + w_varint(len(pairs))
    for p in pairs:
        out += p
    # 末尾**不加** SEnd：客户端自己 pack 出来的 16B 就是
    #   `70 60 02 00 27 70 80 00 13 70 64 01 00 6f 00 00`
    # 读 count=2 读完即结束，连 map 的收口和 bt 的收口都省了（尾字段省略收口）。
    # 多加一个 80 会让客户端 Unpack 多读一格，所以严格照抄。
    return bytes(out)


def _info_bytes(info):
    """Encode native map<int,int>, retaining packed step/version values."""
    vals = info_map(info)
    out = bytearray()
    out += w_header(F_INFO, T_MAP) + w_varint(len(vals))
    for key, value in vals.items():
        out += w_pos(0, key) + w_pos(0, value)
    return bytes(out)


def role_init_field(entries=None):
    """给 Cmd_Role_Init_SC 的 mGuide(tag 66) 用的**完整字段字节**（含头）。

    返回 b"" 表示「不下发」——客户端会当作一条引导都没做，
    这只会发生在存档里确实一条都没有的时候（新档），符合预期。
    """
    if entries is None:
        rows = role_rows_from_merge()
    else:
        rows = _normalize(entries)
    if not rows:
        return b""
    body = _map_body(rows)
    return w_header(INIT_MAP_TAG, T_MAP) + w_varint(len(rows)) + body


INIT_MAP_TAG = 66        # Cmd_Role_Init_SC 里 mGuide 的 tag（role_init_spec.json 实测）


def role_rows_from_merge():
    """从调用方已合并好的 dict 转行；由 duaksrv 传入，避免这里再 import gamedata。"""
    return _LAST_ROWS


_LAST_ROWS = []


def set_rows(rows):
    """由服务端在构造 10102 前调用：把当前存档里的引导行灌进来。"""
    global _LAST_ROWS
    _LAST_ROWS = _normalize(rows)
    return len(_LAST_ROWS)


def _normalize(rows):
    """接受 {key: {...}} 或 [{key:...}] 两种形态，统一成 [(key, dict)]。"""
    if not rows:
        return []
    if isinstance(rows, dict):
        return [(int(k), dict(v or {})) for k, v in rows.items()]
    out = []
    for r in rows:
        if isinstance(r, dict) and "key" in r:
            d = {k: v for k, v in r.items() if k != "key"}
            out.append((int(r["key"]), d))
    return out


def _map_body(rows):
    """把行编码成 map 的「count + 各 pair」部分（不含 map 头）。"""
    out = bytearray()
    for key, v in rows:
        body = bytearray()
        if v.get("iMissionOrLevel"):
            body += w_pos(F_MISSION, int(v["iMissionOrLevel"]))
        if v.get("iVersion"):
            body += w_pos(F_VERSION, int(v["iVersion"]))
        if v.get("iStep"):
            body += w_pos(F_STEP, int(v["iStep"]))
        info = v.get("mInfo")
        if info:
            body += _info_bytes(info)
        # Role_Init 的 map 中每个 CmdGuide value 都是独立结构，必须各自
        # 闭合。旧编码只闭合空值，非空第一项会吞掉后续 pair 或 tag67。
        body += w_send(0)
        out += w_pos(0, int(key)) + w_sbeg(0) + bytes(body)
    return bytes(out)


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []

    print("① 解客户端真实字节（play.log 10.202s）")
    bt1 = bytes.fromhex("70 60 02 00 27 70 80 00 13 70 64 01 00 6f 00 00".replace(" ", ""))
    g1 = parse_bt(bt1)
    print("   ", g1)
    if 39 not in g1:
        fails.append("key 39 未解出")
    if g1.get(39) != {}:
        fails.append("key 39 应为空结构，实为 %r" % (g1.get(39),))
    if g1.get(19, {}).get("mInfo") != {111: 0}:
        fails.append("key 19 mInfo 应为 {111: 0}，实为 %r" % (g1.get(19, {}).get("mInfo"),))

    print()
    print("② 解第二条")
    bt2 = bytes.fromhex("70 60 02 00 27 70 80 00 13 70 64 02 00 2e 00 00".replace(" ", ""))
    g2 = parse_bt(bt2)
    print("   ", g2)
    if g2.get(19, {}).get("mInfo") != {46: 0}:
        fails.append("第二条 mInfo 应为 {46: 0}，实为 %r" % (g2.get(19, {}).get("mInfo"),))

    print()
    print("③ 往返：解出来再编回去，能原样还原客户端字节")
    again = build_bt(g1)
    print("   原始:", bt1.hex(" "))
    print("   重编:", again.hex(" "))
    if again != bt1:
        fails.append("重编字节与客户端原样不一致")
    g3 = parse_bt(again)
    if g3 != g1:
        fails.append("往返后语义不一致: %r != %r" % (g3, g1))
    # 结构合法性：必须能被 sdp 完整解析
    from sdp import parse_struct
    fs, used = parse_struct(again)
    if used != len(again):
        fails.append("重编字节未对齐：解析用 %d / 共 %d" % (used, len(again)))

    print()
    print("④ 空表 = 70 80（与客户端 def.new():pack 一致）")
    empty = build_bt({})
    print("   ", empty.hex(" "))
    if empty != bytes([0x70, 0x80]):
        fails.append("空表应为 70 80，实为 %s" % empty.hex(" "))

    print()
    print("⑤ 合并语义：只增不减")
    import tempfile
    import os
    import state
    import gamedata as gd
    tmp = tempfile.mkdtemp(prefix="wor_guide_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    gd._D = None
    gd.load()
    n1 = gd.guide_merge({39: {}, 19: {"iStep": 2}})
    n2 = gd.guide_merge({19: {"iStep": 1}})          # 旧值不应覆盖新值
    rows = gd.guide_rows()
    print("   首次合并 %d 条，回退尝试 %d 条，结果 %s" % (n1, n2, rows))
    if n1 != 2:
        fails.append("首次合并应为 2 条，实为 %d" % n1)
    if n2 != 0:
        fails.append("旧值回退不应产生变化，实为 %d" % n2)
    step = [r for r in rows if r["key"] == 19]
    if not step or step[0].get("iStep") != 2:
        fails.append("step 被回退写成 %r" % (step,))

    print()
    print("⑥ 10102 的 mGuide 字段（tag 66）")
    set_rows(rows)
    fld = role_init_field()
    print("   %dB: %s" % (len(fld), fld.hex(" ")))
    if not fld or fld[:2] != b"\x6f\x42":
        # tag66 >= 15 -> 头 = (T_MAP<<4)|0x0F = 0x6F，紧跟 varint(66) = 0x42
        fails.append("字段头不对: %s" % (fld[:2].hex(" ") if fld else "empty"))
    # 能被 sdp 完整解析（包一层 SBeg/SEnd 当独立结构验证）
    from sdp import parse_struct
    probe = w_sbeg(0) + fld + w_send(0)
    fs, used = parse_struct(probe)
    if used != len(probe):
        fails.append("mGuide 字段无法被 sdp 对齐解析：%d/%d" % (used, len(probe)))
    else:
        got = fs[0].value
        print("   回读 %d 个字段，tag=%s typ=%s"
              % (len(got), got[0].tag if got else None, got[0].typ if got else None))
        if not got or got[0].tag != 66:
            fails.append("mGuide 的 tag 应为 66，实为 %r" % (got[0].tag if got else None,))

    print()
    print("⑦ 空存档 -> 不下发（返回空字节）")
    set_rows([])
    if role_init_field():
        fails.append("空表应返回空字节")

    print()
    print("⑧ Role_Init 多条记录严格边界（非空首项不得吞后续字段）")
    fld = role_init_field([
        {"key": 1, "iStep": 16},
        {"key": 39},
    ])
    strict_probe = fld + w_pos(67, 123)
    try:
        first, pos = parse_one(strict_probe, 0)
        if first.tag != 66 or first.typ != T_MAP:
            fails.append("严格检查首字段不是 tag66 map")
        else:
            count, items = first.value
            if count != 2 or len(items) != 4:
                fails.append("tag66 应有 2 pair/4 元素，实为 %d/%d"
                             % (count, len(items)))
        second, end = parse_one(strict_probe, pos)
        if second.tag != 67 or second.value != 123:
            fails.append("tag67 被 mGuide 吞掉: %r" % (second,))
        if end != len(strict_probe):
            fails.append("严格检查末尾未对齐: %d/%d" % (end, len(strict_probe)))
    except Exception as exc:
        fails.append("严格边界解析异常: %r" % (exc,))

    print()
    if fails:
        print("✗ 失败 %d 项：" % len(fails))
        for f in fails:
            print("   -", f)
        return 1
    print("✓ 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
