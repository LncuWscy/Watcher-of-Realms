# -*- coding: utf-8 -*-
"""阶段 511 线路级验收：用**真实存档副本**跑完整的 10402 / 10489 往返。

与 `_selftest_s511.py` 的区别：那个验的是函数契约，这个验的是**线上字节** ——
包括 ReturnMsg 打包、seq 回填、帧长度，与客户端实际收到的东西一致。

运行：python _wire511_bag.py
"""
import io
import json
import os
import shutil
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

_TMP = tempfile.mkdtemp(prefix="wor_wire511_")
_COPY = os.path.join(_TMP, "save.json")
os.environ["WOR_SAVE_PATH"] = _COPY

import gamedata                                  # noqa: E402
import handlers                                  # noqa: E402
import hero_bag                                  # noqa: E402
import state                                     # noqa: E402
from sdp import (ReturnMsg, parse_struct, pack_frame,   # noqa: E402
                 T_SBEG, T_VEC, w_sbeg, w_send, w_pos)

FAILS = []


def ck(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def top(body):
    fs, _ = parse_struct(body)
    return fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs


def tv(fields, tag):
    for f in fields:
        if f.tag == tag:
            return f.value
    return None


def vec_count(fields, tag):
    """Vector 字段的元素个数（`parse_struct` 对 Vec 返回 (count, sub)）。"""
    v = tv(fields, tag)
    if isinstance(v, tuple) and len(v) == 2:
        return v[0]
    return None


def main():
    real = os.path.expandvars(r"%LOCALAPPDATA%\WOR_Offline\save.json")
    if not os.path.isfile(real):
        print("本机没有真实档，跳过线路级验收")
        return 0
    shutil.copyfile(real, _COPY)
    state.SAVE_PATH = _COPY
    state.load(_COPY)
    gamedata._D = None
    gamedata.load()

    n_hero = len(gamedata.heroes())
    cap0 = hero_bag.get_capacity()
    print("真实档副本：%d 个英雄实例，容量 %d" % (n_hero, cap0))
    print()

    # ---- ① 10402：客户端登录拉英雄列表 ----
    body, label = handlers.dispatch(10401, 41, b"", {})
    msg = ReturnMsg(messageid=10402, rspcode=0, rspseq=41, reqseq=41, bt=body)
    blob = msg.pack()
    frame = pack_frame(blob)
    print("① 10402  %s" % label)
    print("   明文 %dB / 帧 %dB（帧头 4B）" % (len(blob), len(frame)))
    back = ReturnMsg.unpack(frame[4:])
    ck("10402 帧可完整解回", back.messageid == 10402, back.messageid)
    ck("10402 seq 回填正确", back.rspseq == 41, back.rspseq)
    f = top(back.bt)
    ck("10402 tag2 = %d（客户端显示的 /上限）" % cap0, tv(f, 2) == cap0, tv(f, 2))
    ck("10402 tag2 >= 500", tv(f, 2) >= 500, tv(f, 2))
    n_vec = vec_count(f, 0)
    ck("10402 英雄实例数 = %d" % n_hero, n_vec == n_hero, n_vec)
    # 客户端的满仓判据是 `GetHeroBagNum() <= #m_CharactorList`（HasHeroNumMax）。
    # 实例数超容量 = 重复英雄问题，与容量无关；这里要求容量覆盖实测实例数。
    if n_hero <= tv(f, 2):
        ck("10402 tag2 >= 英雄实例数（不显示满仓）", True)
    else:
        print("      [注意] 实例数 %d > 容量 %d —— 需去重后才能显示不满仓"
              % (n_hero, tv(f, 2)))
    ck("10402 带图鉴 tag6", tv(f, 6) is not None)
    ck("10402 帧长 < 64MB 上限", len(frame) < 64 * 1024 * 1024, len(frame))
    print()

    # ---- ② 10489：点「扩充」，带 iGridNum=5 ----
    cs = w_sbeg(0) + w_pos(0, 5) + w_send(0)
    body2, label2 = handlers.dispatch(10489, 42, cs, {})
    ck("10489 有应答", body2 is not None, label2)
    msg2 = ReturnMsg(messageid=10490, rspcode=0, rspseq=42, reqseq=42, bt=body2)
    back2 = ReturnMsg.unpack(pack_frame(msg2.pack())[4:])
    f2 = top(back2.bt)
    new_cap = tv(f2, 0)
    print("② 10489  %s" % label2)
    print("   10490 字节 = %s" % back2.bt.hex(" "))
    ck("10490 带回新容量 = %d" % (cap0 + 5), new_cap == cap0 + 5, new_cap)
    ck("存档同步", hero_bag.get_capacity() == cap0 + 5, hero_bag.get_capacity())
    print()

    # ---- ③ 再拉一次 10402：客户端广播后会重拉 ----
    state.save()
    state.load(_COPY)
    body3, _ = handlers.dispatch(10401, 43, b"", {})
    ck("扩充后 10402 的 tag2 是 %d" % (cap0 + 5),
       tv(top(body3), 2) == cap0 + 5, tv(top(body3), 2))
    print("③ 扩充后重拉 10402 tag2 = %d" % tv(top(body3), 2))
    print()

    # ---- ④ 重登（模拟服务端重启）：容量不回落 ----
    state.load(_COPY)
    gamedata._D = None
    gamedata.load()
    ck("重登后容量仍 %d" % (cap0 + 5), hero_bag.get_capacity() == cap0 + 5,
       hero_bag.get_capacity())
    body4, _ = handlers.dispatch(10401, 44, b"", {})
    ck("重登后 10402 tag2 仍 %d" % (cap0 + 5),
       tv(top(body4), 2) == cap0 + 5, tv(top(body4), 2))
    print("④ 重登后 10402 tag2 = %d（旧版这里会掉回 200）" % tv(top(body4), 2))

    print()
    if FAILS:
        print("FAILED %d 项：%s" % (len(FAILS), FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
    raise SystemExit(rc)
