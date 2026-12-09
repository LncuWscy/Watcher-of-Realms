import sys, os, tempfile
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
os.environ["WOR_SAVE_PATH"] = os.path.join(tempfile.mkdtemp(), "save.json")
import gamedata, union_state as us, union_battle as B
import handlers, proto2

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


def finish(fuid, boss_data, ctx):
    body = {"iStageId": 5001001, "iFightUid": fuid, "iScore": 0, "iFinishType": 0,
            "stBossData": boss_data}
    return call(10605, {"stCS": body, "iFightSceneType": 0}, ctx=ctx)


ctx, raw, label = call(10603, {"iStageId": 5001001, "iTeamId": 1, "iFightSceneType": 0})
fuid = (ctx.get("fight") or {}).get("uid")
print("fight1 rec_hp =", u["pendingBattles"][str(fuid)]["hp"])
c2, _, l2 = finish(fuid, {"iBossTotalHp": MHP, "iBossRemainHp": MHP - 5000000}, ctx)
print("fight1:", c2.get("response_code", 0), "damage:", u["boss"]["dailyRecords"]["1"]["damage"])

cases = [
    ("total=m_Hp remain=rec-3M", lambda rec: {"iBossTotalHp": MHP, "iBossRemainHp": rec - 3000000}),
    ("total=rec_hp remain=rec-3M", lambda rec: {"iBossTotalHp": rec, "iBossRemainHp": rec - 3000000}),
    ("total=rec_hp remain=rec (0 dmg)", lambda rec: {"iBossTotalHp": rec, "iBossRemainHp": rec}),
    ("total=0 remain=rec-3M", lambda rec: {"iBossRemainHp": rec - 3000000}),
    ("iBossHp=3M (legacy dmg)", lambda rec: {"iBossHp": 3000000}),
    ("iBossHp=rec-3M (legacy hp)", lambda rec: {"iBossHp": rec - 3000000}),
    ("remain=0 (killed)", lambda rec: {"iBossTotalHp": MHP, "iBossRemainHp": 0}),
    ("remain=rec+1 (invalid)", lambda rec: {"iBossTotalHp": MHP, "iBossRemainHp": rec + 1}),
    ("no stBossData", lambda rec: {}),
]
for name, maker in cases:
    u["pendingBattles"].pop(str(fuid), None)
    B.start({"dragon_trial": False}, 5001001, fuid)
    rec_hp = u["pendingBattles"][str(fuid)]["hp"]
    c = dict(ctx)
    c2, raw2, l2 = finish(fuid, maker(rec_hp), c)
    print("%-30s code=%-5s dmg=%-12s %s" % (
        name, c2.get("response_code", 0),
        u["boss"]["dailyRecords"]["1"]["damage"], l2[:70]))
