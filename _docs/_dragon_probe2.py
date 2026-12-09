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


def start_fight():
    c, raw, lab = call(10603, {"iStageId": 5001001, "iTeamId": 1, "iFightSceneType": 0})
    return c, (c.get("fight") or {}).get("uid")


def finish(c, fuid, boss_data, score=0, finish_type=0, include_uid=True):
    body = {"iStageId": 5001001, "iScore": score, "iFinishType": finish_type,
            "stBossData": boss_data}
    if include_uid:
        body["iFightUid"] = fuid
    return call(10605, {"stCS": body, "iFightSceneType": 0}, ctx=c)


print("=== A. 超时（score=0）且正常报文 ===")
c, fuid = start_fight()
c2, raw2, lab2 = finish(c, fuid, {"iBossTotalHp": MHP, "iBossRemainHp": MHP - 7000000})
print("  code=%s dmg=%s len=%d" % (c2.get("response_code", 0),
      u["boss"]["dailyRecords"]["1"]["damage"], len(raw2)))
print("  应答 stSC.iScore =", "0/省略" if len(raw2) < 20 else "有值")

print("\n=== B. 客户端漏发 iFightUid ===")
c, fuid = start_fight()
c2, raw2, lab2 = finish(c, fuid, {"iBossTotalHp": MHP, "iBossRemainHp": MHP - 5000000}, include_uid=False)
print("  code=%s dmg=%s %s" % (c2.get("response_code", 0),
      u["boss"]["dailyRecords"]["1"]["damage"], lab2[:70]))

print("\n=== C. 客户端 HP 缓存比服务端新/旧（remain > rec.hp）===")
c, fuid = start_fight()
rec_hp = u["pendingBattles"][str(fuid)]["hp"]
c2, raw2, lab2 = finish(c, fuid, {"iBossTotalHp": MHP, "iBossRemainHp": rec_hp + 100000})
print("  code=%s dmg=%s %s" % (c2.get("response_code", 0),
      u["boss"]["dailyRecords"]["1"]["damage"], lab2[:70]))

print("\n=== D. 客户端发 iBossTotalHp 与配置不等 ===")
c, fuid = start_fight()
c2, raw2, lab2 = finish(c, fuid, {"iBossTotalHp": 149000000000, "iBossRemainHp": MHP - 9000000})
print("  code=%s dmg=%s %s" % (c2.get("response_code", 0),
      u["boss"]["dailyRecords"]["1"]["damage"], lab2[:70]))
