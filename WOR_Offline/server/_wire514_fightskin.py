# -*- coding: utf-8 -*-
"""阶段514 线路级验收：皮肤必须进**战斗包**（10604 `vHeroFight`）。

## 现象（用户报）
    角色养成那边换肤之后，模型变成了换上皮肤的样子了，
    但是带着这个换号皮肤的角色进入关卡后。把它放下来，模型却没有皮肤，还是原皮。

## 根因
    `CmdHeroData.iSkinId`   = tag **18**  -> 养成界面 / 图鉴 / 队伍列表的模型
    `CmdHeroFight.iSkinId`  = tag **17**  -> **战斗内**单位模型
    阶段513 只写了 `hero.iSkinId` 并推 20008（CmdHeroData），
    而 `gamedata.hero_fights()` 组装 `CmdHeroFight` 时**根本没输出 iSkinId**
    ⇒ 战斗包里的 iSkinId 缺省 = 0 ⇒ 客户端按默认皮渲染。

## 本脚本验什么
  ① 10604 的 `vHeroFight` 里每个英雄都带 tag17 `iSkinId`
  ② 穿皮后该 tag17 的值 == 目标皮肤
  ③ 脱皮后回到 0（或默认皮 id）
  ④ `CmdHeroData`(tag18) 与 `CmdHeroFight`(tag17) **两处同时正确**
     —— 这是"养成界面和战斗内一致"的唯一判据
  ⑤ 帧可完整解回、seq 回填正确

运行：python _wire514_fightskin.py
"""
import os
import shutil
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

_TMP = tempfile.mkdtemp(prefix="wor_wire514_")
_COPY = os.path.join(_TMP, "save.json")
os.environ["WOR_SAVE_PATH"] = _COPY

import gamedata                                   # noqa: E402
import handlers                                   # noqa: E402
import skin_cfg                                   # noqa: E402
import skin_store                                 # noqa: E402
import state                                      # noqa: E402
from sdp import (ReturnMsg, parse_struct, pack_frame,   # noqa: E402
                 T_MAP, T_POS, T_SBEG, T_VEC, w_pos, w_sbeg, w_send)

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


def fight_elems(fields):
    """取出 vHeroFight 的每个元素字段列表。

    ★ 路径是**两层**（第一次写错过）：
        Cmd_Stage_StartChallenge_SC
          tag1 = stInfo  (CmdStartChallengeInfo, SBEG)
            tag3 = vHeroFight (Vector<CmdHeroFight>)
              [元素 SBEG] -> 里面的 tag17 才是 iSkinId
      实测结构（`_wire514` 首跑打印）：
        tag 0 iStageId=1001002
        tag 1 SBEG:
            tag0=1001002  tag2=10001
            tag3 VEC(1) -> 元素 SBEG:
                tag1=iHeroId  tag2=iBaseId  tag3=iLevel
                tag6=mSkillLevel  tag8=iStarLevel  tag9=iSublimLevel
                tag11=mAttr  tag13=iSquadId  tag15=iAwakeningFlag
                tag16=iPower  **tag17=iSkinId**
    """
    # 先找 tag3；找不到就下钻一层 tag1 再找（两种都兼容）
    def find_vec(fs, depth=0):
        v = tv(fs, 3)
        if isinstance(v, tuple) and len(v) == 2:
            return v
        if depth < 2:
            for f in fs:
                if f.typ == T_SBEG:
                    got = find_vec(f.value, depth + 1)
                    if got is not None:
                        return got
        return None

    v = find_vec(fields)
    if not isinstance(v, tuple) or len(v) != 2:
        return []
    out = []
    for it in v[1]:
        if getattr(it, "typ", None) == T_SBEG:
            out.append(it.value)
        elif isinstance(it, list):
            out.append(it)
    return out


def elem_ints(el):
    """元素里所有 POS 字段 -> {tag: value}（标量，不含 map/vec）。"""
    return {f.tag: f.value for f in el if f.typ == T_POS}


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
        print("无真实档，用默认档播种")

    skin_store.seed()
    print("皮肤 owned=%d" % len(skin_store.owned_ids()))
    print()

    # ---- 选一个「有付费皮」的英雄做基准 ----
    target = None
    for h in gamedata.heroes():
        bid = int(h.get("iBaseId") or 0)
        if not skin_cfg.is_hero(bid):
            continue
        pay = [s for s in skin_cfg.hero_skins(bid)
               if int(skin_cfg.skin_row(s).get("m_SkinType") or 0) == 3]
        if pay:
            target = (h, pay[0])
            break
    ck("存档里有带付费皮的英雄", target is not None)
    if not target:
        return finish()
    hero, skin = target
    hid, bid = int(hero["iHeroId"]), int(hero["iBaseId"])
    print("基准：hero %d base %d 皮肤 %d(%s)"
          % (hid, bid, skin, skin_cfg.display_name(skin)))
    print()

    def start_challenge(seq, hero_ids=None):
        """走 10603 -> 10604，返回 (vHeroFight 元素列表, label)。

        ★ `vHeroFight` 由**服务端按请求里的 vHeroId（tag2）或存档队伍**决定，
          不是"我传谁就一定是谁"。实测存档队伍只上阵 1 人（100014），
          所以必须**显式传 hero_ids**，否则测的不是基准英雄。
        """
        cs = w_sbeg(0) + w_pos(0, 1001002) + w_pos(1, 1)
        if hero_ids:
            # tag2 = vHeroId（Vector<int>）。
            # ★ 元素必须是**裸 POS**，不能包 SBEG —— `handlers._ints()` 只收
            #   `x.typ == T_POS`，包了 SBEG 就会读成空表，然后静默退回存档队伍
            #   （第一次就是这么错的：传 100011 却测到了 100014）。
            from sdp import w_header, w_varint, T_VEC
            cs += w_header(2, T_VEC) + w_varint(len(hero_ids))
            for h in hero_ids:
                cs += w_pos(0, int(h))
        cs += w_send(0)
        body, label = handlers.dispatch(10603, seq, cs, {})
        if body is None:
            return [], label
        msg = ReturnMsg(messageid=10604, rspcode=0, rspseq=seq, reqseq=seq, bt=body)
        back = ReturnMsg.unpack(pack_frame(msg.pack())[4:])
        f = top(back.bt)
        return fight_elems(f), label

    # ---- ① 基线：未穿皮肤 ----
    # ★ 显式把基准英雄塞进 vHeroId，让战斗包**一定**包含它。
    els, label = start_challenge(31, [hid])
    print("① 10603(带 vHeroId=%d) -> %s" % (hid, label))
    ck("10604 有 vHeroFight", bool(els), len(els))
    base_hit = None
    for el in els:
        ints = elem_ints(el)
        if ints.get(1) == hid:
            base_hit = ints
            break
    if els:
        print("   战斗包英雄: %s"
              % [(elem_ints(e).get(1), elem_ints(e).get(17)) for e in els])
        ck("★ CmdHeroFight 带 tag17 iSkinId", 17 in elem_ints(els[0]),
           sorted(elem_ints(els[0]).keys()))
        ck("战斗包里包含基准英雄 %d" % hid, base_hit is not None,
           [elem_ints(e).get(1) for e in els])
    if base_hit:
        # ★ 基线值可能是 0（从未穿过）或 `baseId*1000`（脱过皮肤后回默认皮）。
        #   两者都合法 —— `skin_store.undress()` 写的是默认皮 id，不是 0。
        #   第一版断言写死 ==0 才失败；正确判据是「不等于付费皮」。
        v0 = int(base_hit.get(17) or 0)
        print("   基准英雄未穿付费皮时 tag17 = %s（0 或默认 %d 都合法）"
              % (v0, bid * 1000))
        ck("未穿付费皮时 tag17 不是目标皮肤", v0 != skin, v0)
        ck("未穿付费皮时 tag17 ∈ {0, 默认皮}", v0 in (0, bid * 1000), v0)
    print()

    # ---- ② 穿上皮肤 ----
    skin_store.grant([skin])
    ok, why = skin_store.dress(hid, skin)
    ck("dress 成功", ok, why)
    els2, label2 = start_challenge(32, [hid])
    print("② 穿上 %d 后 10603 -> %s" % (skin, label2))
    hit = None
    for el in els2:
        ints = elem_ints(el)
        if ints.get(1) == hid:
            hit = ints
            break
    ck("战斗包里找到基准英雄", hit is not None,
       [(elem_ints(e).get(1), elem_ints(e).get(17)) for e in els2])
    if hit:
        print("   hero %d: tag17 iSkinId = %s（期望 %d）"
              % (hid, hit.get(17), skin))
        ck("★ 战斗包 iSkinId == 目标皮肤", hit.get(17) == skin, hit.get(17))
    print()

    # ---- ③ 两处一致性 ----
    print("③ 养成包(tag18) 与 战斗包(tag17) 是否一致")
    import hero_growth

    def unwrap(v):
        """`proto2.force0()` 会把值包成 {'__force__': True, 'value': N}。"""
        if isinstance(v, dict):
            return int(v.get("value") or 0)
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0

    row = hero_growth.hero_row(gamedata.hero(hid))
    got_hero = unwrap(row.get("iSkinId"))
    got_fight = int((hit or {}).get(17) or 0)
    print("   CmdHeroData.iSkinId  = %s" % got_hero)
    print("   CmdHeroFight.iSkinId = %s" % got_fight)
    ck("两处都等于目标皮肤 %d" % skin,
       got_hero == skin and got_fight == skin, (got_hero, got_fight))
    print()

    # ---- ④ 脱皮肤 ----
    skin_store.undress(hid)
    els3, label3 = start_challenge(33, [hid])
    print("④ 脱皮肤后 10603 -> %s" % label3)
    hit3 = None
    for el in els3:
        ints = elem_ints(el)
        if ints.get(1) == hid:
            hit3 = ints
            break
    ck("脱后战斗包找到该英雄", hit3 is not None)
    if hit3:
        print("   tag17 iSkinId = %s（期望 0 或默认 %d）"
              % (hit3.get(17), bid * 1000))
        ck("脱后 tag17 回 0/默认", int(hit3.get(17) or 0) in (0, bid * 1000),
           hit3.get(17))
    print()

    # ---- ⑤ 整队都带 tag17 ----
    print("⑤ 每个上阵英雄都带 tag17")
    missing = []
    for el in els2:
        ints = elem_ints(el)
        if 17 not in ints:
            missing.append(ints.get(1))
    ck("整队都带 tag17", not missing, missing)
    print("   上阵 %d 人，缺 tag17 的 %d 人" % (len(els2), len(missing)))
    print()

    # ---- ⑥ 帧长合理 ----
    body, _ = handlers.dispatch(10603, 34,
                                w_sbeg(0) + w_pos(0, 1001002) + w_pos(1, 1) + w_send(0), {})
    msg = ReturnMsg(messageid=10604, rspcode=0, rspseq=34, reqseq=34, bt=body)
    frame = pack_frame(msg.pack())
    print("⑥ 10604 帧 %dB（明文 %dB）" % (len(frame), len(body)))
    ck("帧长合理 < 64KB", len(frame) < 65536, len(frame))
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
