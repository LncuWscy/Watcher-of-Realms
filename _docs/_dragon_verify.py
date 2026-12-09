import sys, os, tempfile
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
os.environ["WOR_SAVE_PATH"] = os.path.join(tempfile.mkdtemp(), "save.json")
import gamedata, union_state as us, union_battle as B
import handlers, proto2
from sdp import parse_struct

gamedata.load()
gamedata.doc()["stages"] = {"1003006": 3}
hero = gamedata.add_hero(2001)
gamedata.set_team(1, [[hero["iHeroId"], 1, 0]])
u = us.union()
u["id"] = 123
u["name"] = "T"
u["post"] = 1
u["members"] = [{"uid": us.my_uid(), "zone": 1, "name": "Me", "level": 1, "post": 1}]
gamedata.add_item(10, 30)
B.daily()
MHP = 150000000000


def call(op, values, ctx=None, seq=0):
    ctx = {} if ctx is None else ctx
    ctx.pop("response_code", None)
    raw, label = handlers.dispatch(op, seq=seq, cs=proto2.enc_wrap(op, values), ctx=ctx)
    return ctx, raw, label


def score_of(raw):
    """Read stSC.iScore back out of the 10606 body."""
    fields, _ = parse_struct(raw)
    st = next((f for f in fields if f.tag == 1), None)
    if st is None:
        return None
    for f in st.value:
        if f.tag == 1:
            return f.value
    return 0


def start_fight():
    c, raw, lab = call(10603, {"iStageId": 5001001, "iTeamId": 1, "iFightSceneType": 0})
    return c, (c.get("fight") or {}).get("uid")


def finish(c, fuid, boss_data, score=0, finish_type=0):
    body = {"iStageId": 5001001, "iFightUid": fuid, "iScore": score,
            "iFinishType": finish_type, "stBossData": boss_data}
    return call(10605, {"stCS": body, "iFightSceneType": 0}, ctx=c)


print("=== A. 打到时间结束（score=0）但打了 7,000,000 ===")
c, fuid = start_fight()
c2, raw2, lab2 = finish(c, fuid, {"iBossTotalHp": MHP, "iBossRemainHp": MHP - 7000000})
print("  code=%s dmg=%s  回给客户端的 iScore=%s" % (
    c2.get("response_code", 0), u["boss"]["dailyRecords"]["1"]["damage"], score_of(raw2)))

print("\n=== B. 0 伤害超时（仍应回 0，不算一局胜利）===")
u["pendingBattles"].clear()
c, fuid = start_fight()
rec_hp = u["pendingBattles"][str(fuid)]["hp"]
c2, raw2, lab2 = finish(c, fuid, {"iBossTotalHp": MHP, "iBossRemainHp": rec_hp})
print("  code=%s dmg=%s  iScore=%s" % (
    c2.get("response_code", 0), u["boss"]["dailyRecords"]["1"]["damage"], score_of(raw2)))

print("\n=== C. 打赢（score=3）不受影响 ===")
u["pendingBattles"].clear()
c, fuid = start_fight()
c2, raw2, lab2 = finish(c, fuid, {"iBossTotalHp": MHP, "iBossRemainHp": MHP - 9000000}, score=3)
print("  code=%s dmg=%s  iScore=%s" % (
    c2.get("response_code", 0), u["boss"]["dailyRecords"]["1"]["damage"], score_of(raw2)))

print("\n=== D. 练习/训练局（trial）保持 0 ===")
c, fuid = start_fight()
c2, raw2, lab2 = finish(c, fuid, {"iBossTotalHp": MHP, "iBossRemainHp": MHP - 1000000}, score=0,
                        finish_type=0)
print("  code=%s dmg=%s  iScore=%s" % (
    c2.get("response_code", 0), u["boss"]["dailyRecords"]["1"]["damage"], score_of(raw2)))
