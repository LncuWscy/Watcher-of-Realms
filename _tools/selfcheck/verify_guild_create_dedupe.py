# -*- coding: utf-8 -*-
"""回归：21403 重复建会不得生成第二个公会（bugreport_20261205_222104）。"""
import os, sys, tempfile

sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import state, gamedata, union_state as us, union_handlers as uh

def fresh():
    state.SAVE_PATH = os.path.join(tempfile.mkdtemp(prefix="gf_"), "save.json")
    gamedata._D = None
    return us.union()

fails = []

u = fresh()
b, l = uh.HANDLERS[uh.OP_CREATE_CS]({"cs": b""})
if not u["id"] or len(u["members"]) != 1:
    fails.append("fresh create did not produce a valid guild")
print("1", l, "id", u["id"], "name", u["name"], "members", len(u["members"]))

id1 = u["id"]
b, l = uh.HANDLERS[uh.OP_CREATE_CS]({"cs": b""})
if u["id"] != id1 or len(u["members"]) != 1:
    fails.append("id>0 duplicate create changed the guild")
print("2", l, "id", u["id"], "same", u["id"] == id1)

u = fresh()
uh.create_union(name="LABO")
u["id"] = 0; u["name"] = ""; u["members"] = []; u["post"] = 0
u.setdefault("meta", {})["lastUnion"] = {"id": 157990, "name": "labo"}
b, l = uh.HANDLERS[uh.OP_CREATE_CS]({"cs": b""})
if u["id"] != 157990 or u["name"] != "labo" or len(u["members"]) != 1:
    fails.append("snapshot restore did not reuse the old guild")
print("3", l, "id", u["id"], "name", u["name"], "members", len(u["members"]))

u = fresh()
uh.create_union(name="KEEP")
u["id"] = 0; u["post"] = 0
old_name, old_mem = u["name"], len(u["members"])
b, l = uh.HANDLERS[uh.OP_CREATE_CS]({"cs": b""})
if not u["id"] or u["name"] != old_name or len(u["members"]) != old_mem:
    fails.append("idless live guild was rebuilt instead of reused")
print("4", l, "id", u["id"], "name_kept", u["name"] == old_name, "members_kept", len(u["members"]) == old_mem)

if fails:
    print("FAIL: " + "; ".join(fails))
    sys.exit(1)
print("ALL PASS")
