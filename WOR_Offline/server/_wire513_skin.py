# -*- coding: utf-8 -*-
"""阶段 513 线路级验收：用**真实存档副本**跑完整的皮肤四包往返。

与 `skin_handlers._selftest()` 的区别：那个验的是函数契约，这个验的是**线上字节** ——
ReturnMsg 打包、seq 回填、帧长、以及客户端实际会怎么解回来。

覆盖：
  ① 22301 → 22302   map 条目数 == 已拥有数；每个 key 都真能反查到配置行
  ② 22303 Dress     存档 iSkinId 变化 + **推 20008**（客户端唯一刷新来源）
  ③ 重登再拉 22301   皮肤还在（不是内存态）
  ④ 22303 UnDress   回默认；仍推 20008
  ⑤ 22303 越权      别人的皮肤被拒；**不推** 20008（界面保持原样 = 玩家看得出没成）
  ⑥ 22303 伪造      不存在的 heroId / skinId
  ⑦ 22305 → 22306   uiSkinId 回填；重复领被拒
  ⑧ 20207 Push_Skin_Add 编码可被客户端解回
  ⑨ 帧长 / seq / 大 map 不超 64MB

运行：python _wire513_skin.py
"""
import os
import shutil
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

_TMP = tempfile.mkdtemp(prefix="wor_wire513_")
_COPY = os.path.join(_TMP, "save.json")
os.environ["WOR_SAVE_PATH"] = _COPY

import builders                                    # noqa: E402
import gamedata                                    # noqa: E402
import handlers                                    # noqa: E402
import proto2                                      # noqa: E402
import skin_cfg                                    # noqa: E402
import skin_handlers as SH                         # noqa: E402
import skin_store                                  # noqa: E402
import state                                       # noqa: E402
from sdp import (ReturnMsg, parse_struct, pack_frame,   # noqa: E402
                 T_MAP, T_SBEG, T_VEC, w_pos, w_sbeg, w_send)

FAILS = []


def ck(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def top(body):
    fs, _ = parse_struct(body)
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        return fs[0].value
    return fs


def tv(fields, tag):
    for f in fields:
        if f.tag == tag:
            return f.value
    return None


def map_keys(mp):
    """`parse_struct` 把 MAP 解成**扁平的 field 列表**（key,value,key,value…），
    这里取出全部 key（偶数位）。count 在 `mp[0]`。"""
    if not isinstance(mp, tuple):
        return []
    flat = mp[1]
    return [int(flat[i].value) for i in range(0, len(flat), 2)]


def roundtrip(op, seq, cs, ctx=None):
    """走一遍 handlers.dispatch + ReturnMsg + 帧，返回 (解回的字段, pushes, label)。"""
    c = ctx if ctx is not None else {}
    body, label = handlers.dispatch(op, seq, cs, c)
    if body is None:
        return None, [], label
    msg = ReturnMsg(messageid=op + 1, rspcode=0, rspseq=seq, reqseq=seq, bt=body)
    back = ReturnMsg.unpack(pack_frame(msg.pack())[4:])
    assert back.messageid == op + 1, back.messageid
    assert back.rspseq == seq, back.rspseq
    return top(back.bt), handlers.post_push(c, op), label


def main():
    real = os.path.expandvars(r"%LOCALAPPDATA%\WOR_Offline\save.json")
    if os.path.isfile(real):
        shutil.copyfile(real, _COPY)
        state.SAVE_PATH = _COPY
        state.load(_COPY)
        gamedata._D = None
        gamedata.load()
        print("真实档副本：%d 个英雄实例" % len(gamedata.heroes()))
    else:
        state.SAVE_PATH = _COPY
        gamedata.load()
        gamedata.seed_heroes()
        print("本机没有真实档，用默认档播种")

    # 播种皮肤（真实档里没有 skins 块 -> 这一步就是"老档升级"的实际路径）
    n_seed = skin_store.seed()
    print("皮肤播种：新增 %d，现拥有 %d" % (n_seed, len(skin_store.owned_ids())))
    print()

    heroes = gamedata.heroes()
    h4 = [h for h in heroes if int(h.get("iBaseId")) == 2004]
    ck("存档里有 base 2004 的英雄（换肤测试基准）", bool(h4))
    if not h4:
        return finish()
    hid = int(h4[0].get("iHeroId"))
    bid = 2004
    pay = 2004100                      # 萨拉查·霹雳狂想（SkinType=3 付费皮）
    dflt = skin_cfg.default_skin(bid)  # 2004000
    other = 2006100                    # 马尔丽·大洋圣歌（别人的皮）

    # ---- ① 22301 -> 22302 ----
    f, pushes, label = roundtrip(22301, 41, b"")
    print("① 22301  %s" % label)
    ck("22301 有应答", f is not None)
    mp = tv(f, 0) if f else None
    owned_now = [s for s in skin_store.owned_ids() if skin_cfg.is_grantable(s)]
    ck("22302 tag0 是 map", isinstance(mp, tuple) and len(mp) == 2, type(mp))
    if isinstance(mp, tuple):
        ck("22302 map 条目数 == 已拥有数 %d" % len(owned_now), mp[0] == len(owned_now),
           (mp[0], len(owned_now)))
        keys = map_keys(mp)
        # 每个 key 都要能在配置里反查到宿主 —— 否则客户端拿到的是"幽灵皮肤"
        ghost = [k for k in keys if not skin_cfg.skin_row(k)]
        ck("22302 里没有配置查不到的 skinId", not ghost, ghost[:5])
        ck("22302 不含 SkinType=0 的占位行",
           all(skin_cfg.is_grantable(k) for k in keys),
           [k for k in keys if not skin_cfg.is_grantable(k)][:5])
    ck("22301 不产生推送", not pushes, [p[0] for p in pushes])
    print()

    # ---- ② 22303 Dress ----
    skin_store.grant([pay])
    cs = w_sbeg(0) + w_pos(0, SH.OPT_DRESS) + w_pos(1, hid) + w_pos(2, pay) + w_send(0)
    f2, pushes2, label2 = roundtrip(22303, 42, cs)
    print("② 22303  %s" % label2)
    ck("22303 有应答且是空结构", f2 is not None and f2 == [])
    ck("存档 iSkinId = %d" % pay, int((gamedata.hero(hid) or {}).get("iSkinId")) == pay,
       (gamedata.hero(hid) or {}).get("iSkinId"))
    ops = [p[0] for p in pushes2]
    ck("换肤后推了 20008（客户端唯一刷新来源）", 20008 in ops, ops)
    if 20008 in pushes2:
        raw = [p[1] for p in pushes2 if p[0] == 20008][0]
        ck("20008 里含 iSkinId 的 varint 编码",
           bytes([0x84, 0xA9, 0x7A]) in raw)
        ck("20008 帧长合理", len(raw) < 4096, len(raw))
    ck("post_push 不带出无关推送", len(pushes2) <= 4, ops)
    print()

    # ---- ③ 重登后仍然穿着 ----
    gamedata.flush()
    state.load(_COPY)
    gamedata._D = None
    gamedata.load()
    print("③ 重登")
    ck("重登后 iSkinId 仍是 %d" % pay,
       int((gamedata.hero(hid) or {}).get("iSkinId")) == pay,
       (gamedata.hero(hid) or {}).get("iSkinId"))
    f3, _, _ = roundtrip(22301, 43, b"")
    mp3 = tv(f3, 0) if f3 else None
    if isinstance(mp3, tuple):
        keys = set(map_keys(mp3))
        ck("重登后 22302 里仍有 %d" % pay, pay in keys, sorted(keys)[:5])
    print()

    # ---- ④ 22303 UnDress ----
    cs = w_sbeg(0) + w_pos(0, SH.OPT_UNDRESS) + w_pos(1, hid) + w_send(0)
    f4, pushes4, label4 = roundtrip(22303, 44, cs)
    print("④ 22303  %s" % label4)
    ck("脱后 iSkinId 回默认 %d" % dflt,
       int((gamedata.hero(hid) or {}).get("iSkinId")) == dflt,
       (gamedata.hero(hid) or {}).get("iSkinId"))
    ck("脱皮肤也推 20008", 20008 in [p[0] for p in pushes4],
       [p[0] for p in pushes4])
    print()

    # ---- ⑤ 越权：别人的皮肤 ----
    cs = w_sbeg(0) + w_pos(0, SH.OPT_DRESS) + w_pos(1, hid) + w_pos(2, other) + w_send(0)
    f5, pushes5, label5 = roundtrip(22303, 45, cs)
    print("⑤ 越权  %s" % label5)
    ck("别人的皮肤被拒（label 里有拒绝原因）", "拒绝" in label5, label5)
    ck("被拒时不推 20008（界面保持原样）",
       20008 not in [p[0] for p in pushes5], [p[0] for p in pushes5])
    ck("被拒时仍回 22304 空 SC（客户端不会卡等待）", f5 == [], f5)
    print()

    # ---- ⑥ 伪造 id ----
    cs = w_sbeg(0) + w_pos(0, SH.OPT_DRESS) + w_pos(1, 987654) + w_pos(2, pay) + w_send(0)
    f6, pushes6, label6 = roundtrip(22303, 46, cs)
    print("⑥ 伪造  %s" % label6)
    ck("不存在的 heroId 被拒", "拒绝" in label6, label6)
    ck("不推 20008", 20008 not in [p[0] for p in pushes6])

    cs = w_sbeg(0) + w_pos(0, SH.OPT_DRESS) + w_pos(1, hid) + w_pos(2, 123) + w_send(0)
    f7, pushes7, label7 = roundtrip(22303, 47, cs)
    print("      %s" % label7)
    ck("不存在的 skinId 被拒", "拒绝" in label7, label7)
    print()

    # ---- ⑦ 22305 -> 22306 ----
    cs = w_sbeg(0) + w_pos(0, pay) + w_send(0)
    f8, pushes8, label8 = roundtrip(22305, 48, cs)
    print("⑦ 22305  %s" % label8)
    ck("22306 回带 uiSkinId", f8 is not None and tv(f8, 0) == pay,
       tv(f8, 0) if f8 else None)

    f9, _, label9 = roundtrip(22305, 49, cs)
    print("      %s" % label9)
    ck("重复领取被拒", "拒绝" in label9, label9)
    ck("重复领取仍回 22306（客户端红点状态由自己维护）", f9 is not None)
    print()

    # ---- ⑧ 20207 编码 ----
    add = proto2.enc_wrap(20207, {"iSkinId": pay})
    print("⑧ 20207 字节 = %s" % add.hex(" "))
    ck("20207 外层 SBeg(0)/SEnd(0)", add[0] == 0x70 and add[-1] == 0x80)
    ck("20207 含 tag0 + 2004100 varint",
       bytes([0x00, 0x84, 0xA9, 0x7A]) in add)
    mp_add = ReturnMsg.unpack(pack_frame(
        ReturnMsg(messageid=20207, rspcode=0, rspseq=0, reqseq=0, bt=add).pack())[4:])
    ck("20207 帧可完整解回", mp_add.messageid == 20207)
    print()

    # ---- ⑨ 满图鉴（424 个皮肤）的帧长 ----
    added = skin_store.grant_all(0)
    print("⑨ 发齐全部皮肤：新增 %d，总拥有 %d"
          % (len(added), len(skin_store.owned_ids())))
    body_all, label_all = handlers.dispatch(22301, 50, b"", {})
    msg = ReturnMsg(messageid=22302, rspcode=0, rspseq=50, reqseq=50, bt=body_all)
    frame = pack_frame(msg.pack())
    print("   22302 %s：明文 %dB / 帧 %dB" % (label_all, len(body_all), len(frame)))
    ck("满图鉴帧 < 64MB", len(frame) < 64 * 1024 * 1024, len(frame))
    ck("满图鉴帧 < 64KB（单帧合理上界）", len(frame) < 65536, len(frame))
    back = ReturnMsg.unpack(frame[4:])
    fz = top(back.bt)
    mpz = tv(fz, 0)
    if isinstance(mpz, tuple):
        ck("满图鉴 map 条目数 = 已拥有数", mpz[0] == len(skin_store.owned_ids()), mpz[0])
    print()

    # ---- ⑩ 坏包 / 未知 op 不拖垮连接 ----
    f10, _, label10 = roundtrip(22303, 51, b"\xff\xff\xff")
    print("⑩ 乱字节 22303 -> %s" % label10)
    ck("乱字节不抛异常", label10 is not None)
    b, l = handlers.dispatch(19998, 52, b"", {})
    ck("未知 op 返回 None（交回通用兜底）", b is None)
    return finish()


def finish():
    print()
    if FAILS:
        print("FAIL (%d)" % len(FAILS))
        for f in FAILS:
            print("  -", f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
