# -*- coding: utf-8 -*-
"""Boss 结算「打到时间结束没有伤害结算」的回归自检（隔离存档，不碰玩家真档）。

现象（客户反馈）：打公会龙打到时间结束，直接跳回选龙界面，没有伤害结算。
根因：超时/团灭时客户端报 iScore=0（它按"这局赢没赢"给分），服务端原样回 0；
原生结算界面用 iScore>0 判断这一刀算不算数，回 0 就跳过结算直接退回选 Boss 页 ——
票已经扣了、服务端 damage 也记了，只是没人告诉玩家。

同一条契约适用于公会龙（union_battle）与双子 Boss（two_heads）；
周 Boss（titan_ruins）早已按这个口径实现。本文件只测「回给客户端的 iScore」，
不重跑战斗。

用法：python _tools/selfcheck/verify_dragon_settlement.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))), "WOR_Offline", "server"))
os.environ["WOR_SAVE_PATH"] = os.path.join(tempfile.mkdtemp(prefix="wor_dset_"),
                                           "save.json")

import gamedata                     # noqa: E402
import handlers                     # noqa: E402
import proto2                       # noqa: E402
import two_heads                    # noqa: E402
import union_battle                 # noqa: E402
import union_state as us            # noqa: E402
from sdp import parse_struct        # noqa: E402

BOSS_HP = 150000000000              # BossBase[1].m_Hp
STAGE = 5001001                     # BossBase[1].m_StageID

fails = []
_seq = [0]


def chk(cond, msg):
    print(("   ok   " if cond else "   FAIL ") + msg)
    if not cond:
        fails.append(msg)


def call(op, values, ctx=None):
    _seq[0] += 1
    ctx = {} if ctx is None else ctx
    ctx.pop("response_code", None)
    raw, label = handlers.dispatch(op, seq=_seq[0],
                                   cs=proto2.enc_wrap(op, values), ctx=ctx)
    return ctx, raw, label


def finish(c, fuid, remain, score=0, finish_type=0):
    body = {"iStageId": STAGE, "iFightUid": fuid, "iScore": score,
            "iFinishType": finish_type,
            "stBossData": {"iBossTotalHp": BOSS_HP, "iBossRemainHp": remain}}
    return call(10605, {"stCS": body, "iFightSceneType": 0}, ctx=c)


def finish_silent(c, fuid, score=0):
    """真机包：公会龙的 10605 不带 stBossData（见 union_battle.attempt_damage）。"""
    body = {"iStageId": STAGE, "iFightUid": fuid, "iScore": score,
            "iFinishType": 0}
    return call(10605, {"stCS": body, "iFightSceneType": 0}, ctx=c)


def reply_score(raw):
    """10606 stSC.iScore（字段被省略时客户端读成 0）。

    报文是「外层容器(tag0) → stSC(tag1) → 各字段」，两层都要下钻：
    只取一层会永远拿到 None，测试就成了假绿。
    """
    fields, _ = parse_struct(raw)
    for outer in fields:
        if not hasattr(outer.value, "__iter__"):
            continue
        for st in outer.value:
            if st.tag != 1 or not hasattr(st.value, "__iter__"):
                continue
            for f in st.value:
                if f.tag == 1:
                    return int(f.value)
            return 0
    return None


def setup():
    gamedata.load()
    gamedata.doc()["stages"] = {"1003006": 3}       # 解锁公会的关卡
    hero = gamedata.add_hero(2001)
    gamedata.set_team(1, [[hero["iHeroId"], 1, 0]])
    u = us.union()
    u["id"] = 123
    u["name"] = "TestGuild"
    u["post"] = 1
    u["members"] = [{"uid": us.my_uid(), "zone": 1, "name": "Me",
                     "level": 1, "post": 1}]
    gamedata.add_item(10, 30)                       # 龙票
    union_battle.daily()


def start():
    c, _raw, _lab = call(10603, {"iStageId": STAGE, "iTeamId": 1,
                                 "iFightSceneType": 0})
    fuid = (c.get("fight") or {}).get("uid")
    rec_hp = us.union()["pendingBattles"][str(fuid)]["hp"]
    return c, fuid, rec_hp


def damage_of():
    return int(us.union()["boss"]["dailyRecords"].get("1", {}).get("damage") or 0)


def twins_finish_checks():
    """双子 Boss 走的是同一条 iScore 契约（它自己不做结算，只回预览分）。"""
    if not two_heads.unlocked():
        chk(True, "双子 Boss 未解锁，跳过（不影响公会龙结论）")
        return
    us.union()["boss"]["progress"] = 8
    us.union()["boss"]["killed"] = list(range(1, 8))
    _seq[0] += 1
    ctx = {}
    raw, lab = handlers.dispatch(
        10603, seq=_seq[0],
        cs=proto2.enc_wrap(10603, {"iStageId": 4601001,
                                   "vFightHeros": [{"iHeroId": us.find_member() and 0,
                                                    "iSquadId": 1}]}),
        ctx=ctx)
    fuid = (ctx.get("fight") or {}).get("uid")
    if not fuid:
        chk(True, "双子 Boss 无法开战（%s），跳过" % lab[:40])
        return
    body = {"stCS": {"iStageId": 4601001, "iFightUid": fuid, "iScore": 0,
                     "stBossData": {"iBossHp": 45000000}}}
    ctx2 = {}
    raw2, lab2 = handlers.dispatch(10605, seq=_seq[0] + 1,
                                   cs=proto2.enc_wrap(10605, body), ctx=ctx2)
    got = reply_score(raw2)
    chk(ctx2.get("response_code", 0) == 0 and got == 1,
        "双子 Boss 超时回 iScore=1（实得 %s，%s）" % (got, lab2[:40]))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    setup()

    print("① 打到时间结束（score=0）但打掉了血 —— 必须回 iScore>=1")
    c, fuid, rec_hp = start()
    c2, raw, lab = finish(c, fuid, rec_hp - 7000000)
    got = reply_score(raw)
    print("    服务端记的伤害 %d，回给客户端的 iScore=%s" % (damage_of(), got))
    chk(c2.get("response_code", 0) == 0, "结算未被拒绝")
    chk(damage_of() == 7000000, "伤害照常记账")
    chk(got == 1, "回 iScore=1（原生界面据此进入伤害结算）")

    print("② 0 伤害超时 —— 没有可结算的东西，仍回 0")
    c, fuid, rec_hp = start()
    c2, raw, _lab = finish(c, fuid, rec_hp)
    got = reply_score(raw)
    print("    回给客户端的 iScore=%s" % got)
    chk(c2.get("response_code", 0) == 0, "结算未被拒绝")
    chk(got == 0, "回 iScore=0（不伪造胜利）")

    print("③ 正常打赢（score=3）—— 原样透传")
    c, fuid, rec_hp = start()
    c2, raw, _lab = finish(c, fuid, rec_hp - 9000000, score=3)
    got = reply_score(raw)
    chk(c2.get("response_code", 0) == 0 and got == 3, "回 iScore=3（实得 %s）" % got)

    print("④ 中途退出（iFinishType=2）且打了血 —— 同样回 iScore>=1")
    c, fuid, rec_hp = start()
    c2, raw, _lab = finish(c, fuid, rec_hp - 4000000, finish_type=2)
    got = reply_score(raw)
    chk(c2.get("response_code", 0) == 0 and got == 1,
        "回 iScore=1（实得 %s）" % got)

    print("⑤ 战斗内重开（iFinishType=1）不结算、不扣票")
    tickets = gamedata.item_count(10)
    before = damage_of()
    c, fuid, _rec_hp = start()
    c2, _raw, _lab = finish(c, fuid, 0, finish_type=1)
    chk(c2.get("response_code", 0) == 0, "重开被接受")
    chk(gamedata.item_count(10) == tickets, "重开不扣票")
    chk(damage_of() == before, "重开不记伤害")
    chk(us.union()["pendingBattles"][str(fuid)]["format"] == "restart-discarded",
        "标记为 restart-discarded")

    print("⑥ 双子 Boss：超时同样必须回 iScore>=1")
    twins_finish_checks()

    print("⑦ 真机包（不带 stBossData）必须照样扣血，并在打空后解锁下一档")
    hp_before = union_battle.info_map()["1"]["iCurBossHp"]
    dmg_before = damage_of()
    c, fuid, _rec_hp = start()
    c2, raw, _lab = finish_silent(c, fuid)
    got = reply_score(raw)
    hp_after = union_battle.info_map()["1"]["iCurBossHp"] if "1" in union_battle.info_map() else 0
    print("    伤害 %d -> %d ；iCurBossHp %d -> %d ；回 iScore=%s"
          % (dmg_before, damage_of(), hp_before, hp_after, got))
    chk(c2.get("response_code", 0) == 0, "结算未被拒绝")
    chk(damage_of() > dmg_before, "静默包也记账伤害（旧实现在这里恒为 0）")
    chk(hp_after < hp_before, "血条真的往下降")
    chk(bool(got) and got >= 1, "回 iScore>=1（原生界面据此进入伤害结算）")

    # 静默包里唯一的胜负信号是 iScore：赢了 = 龙被打死 = 这一档打空。
    print("    ② 静默包 + 打赢（iScore=3）—— 一把就该打空简单难度")
    c, fuid, _rec_hp = start()
    c2, _raw, _lab = finish_silent(c, fuid, score=3)
    print("    progress=%s 伤害=%d" % (us.union()["boss"]["progress"], damage_of()))
    chk(int(us.union()["boss"]["progress"]) == 2, "打空简单难度后解锁第 2 档")
    info = union_battle.info_map()
    chk("2" in info and int(info["2"]["iRefreshTime"]) > 0,
        "mBossInfo 里第 2 档可见（客户端的 IsBossUnlock 只看 iRefreshTime ~= nil）")
    chk("1" in info and int(info["1"]["iCurBossHp"]) <= BOSS_HP - 30000000,
        "已打穿的简单难度血量停在打空位置")

    print("\n%s（%d 处失败）" % ("ALL PASS" if not fails else "FAILED", len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
