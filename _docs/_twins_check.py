import sys, os, tempfile
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
os.environ["WOR_SAVE_PATH"] = os.path.join(tempfile.mkdtemp(), "save.json")
import gamedata, union_state as us, two_heads as T
import handlers, proto2
from sdp import parse_struct

gamedata.load()
d = gamedata.doc()
d["stages"] = {"1003006": 3, "1008004": 3}
hero = gamedata.add_hero(2001)
gamedata.set_team(1, [[hero["iHeroId"], 1, 0]])
u = us.union()
u["id"] = 123
u["name"] = "T"
u["post"] = 1
u["members"] = [{"uid": us.my_uid(), "zone": 1, "name": "Me", "level": 1, "post": 1}]
u["boss"]["progress"] = 8
u["boss"]["killed"] = list(range(1, 8))
gamedata.add_item(84, 10)
print("two_heads.unlocked():", T.unlocked())


def call(op, values, ctx=None, seq=0):
    ctx = {} if ctx is None else ctx
    ctx.pop("response_code", None)
    raw, lab = handlers.dispatch(op, seq=seq, cs=proto2.enc_wrap(op, values), ctx=ctx)
    return ctx, raw, lab


def score_of(raw):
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


ctx, raw, lab = call(10603, {"iStageId": 4601001, "vFightHeros": [{"iHeroId": hero["iHeroId"], "iSquadId": 1}]}, seq=1)
print("start:", lab[:70], "code:", ctx.get("response_code"), "uid:", (ctx.get("fight") or {}).get("uid"))
fuid = (ctx.get("fight") or {}).get("uid")
if fuid:
    for label, hp in (("打了 45M（超时 score=0）", 45000000), ("0 伤害", 0)):
        ctx2, raw2, lab2 = call(10605, {"stCS": {"iStageId": 4601001, "iFightUid": fuid,
                                                 "iScore": 0, "stBossData": {"iBossHp": hp}}},
                                ctx=dict(ctx), seq=2)
        print("%-24s code=%s  iScore=%s  %s" % (label, ctx2.get("response_code", 0),
                                                score_of(raw2), lab2[:50]))
