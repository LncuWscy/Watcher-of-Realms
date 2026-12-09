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
SEQ = [0]


def call(op, values, ctx=None):
    SEQ[0] += 1
    ctx = {} if ctx is None else ctx
    ctx.pop("response_code", None)
    raw, label = handlers.dispatch(op, seq=SEQ[0], cs=proto2.enc_wrap(op, values), ctx=ctx)
    return ctx, raw, label


def start_fight():
    c, raw, lab = call(10603, {"iStageId": 5001001, "iTeamId": 1, "iFightSceneType": 0})
    return c, (c.get("fight") or {}).get("uid")


def finish(c, fuid, boss_data, score=0, finish_type=0):
    body = {"iStageId": 5001001, "iFightUid": fuid, "iScore": score,
            "iFinishType": finish_type, "stBossData": boss_data}
    return call(10605, {"stCS": body, "iFightSceneType": 0}, ctx=c)


def dump(raw):
    fields, _ = parse_struct(raw)
    out = []
    for f in fields:
        if f.tag == 1 and hasattr(f.value, "__iter__"):
            for g in f.value:
                out.append((g.tag, g.value))
        else:
            out.append((f.tag, f.value))
    return out


cases = [
    ("A. 时间结束 score=0 打 7M", 0, MHP - 7000000, 0),
    ("B. 0 伤害超时", 0, None, 0),
    ("C. 打赢 score=3 打 9M", 3, MHP - 9000000, 0),
    ("D. 中途退出 finishType=2 打 4M", 0, MHP - 4000000, 2),
]
for name, sc, remain, ftype in cases:
    c, fuid = start_fight()
    rec_hp = u["pendingBattles"][str(fuid)]["hp"]
    bd = {"iBossTotalHp": MHP, "iBossRemainHp": rec_hp if remain is None else remain}
    c2, raw2, lab2 = finish(c, fuid, bd, score=sc, finish_type=ftype)
    print("%-30s code=%-3s len=%-3d fields=%s" % (
        name, c2.get("response_code", 0), len(raw2), dump(raw2)))
