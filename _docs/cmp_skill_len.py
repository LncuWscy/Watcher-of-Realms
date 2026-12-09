
# -*- coding: utf-8 -*-
import sys, struct, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim

def load(p, name):
    t = delim.parse_table(open(p,"rb").read(), name=name)
    by = {}
    for i,e in enumerate(t["dict"]): by.setdefault(e["key"][0], []).append(i)
    return t, by

OLD = r"D:\Yx\WOR\_docs\muf.bak-pre154\Skill.bytes"
NEW = r"D:\Yx\WOR\_docs\new154\muf\Skill.bytes"
CUR = r"D:\Yx\WOR\_docs\muf\Skill.bytes"
to, bo = load(OLD, "Skill")
tn, bn = load(NEW, "Skill")
tc, bc = load(CUR, "Skill")
print("OLD rows", len(to["dict"]), "fields", len(to["schema"]))
print("NEW rows", len(tn["dict"]), "fields", len(tn["schema"]))
print("CUR rows", len(tc["dict"]), "fields", len(tc["schema"]))
so = [s["name"] for s in to["schema"]]
sn = [s["name"] for s in tn["schema"]]
print("schema same:", so == sn)
if so != sn:
    print(" old-only:", [x for x in so if x not in sn])
    print(" new-only:", [x for x in sn if x not in so])
ids = [238001,238030,238033,238034,238099,238050,238003,238007,238008,238065,
       243901,243930,243999,243908,243940,243950,243903,243905,243907,
       242201,242230,242212,242299,242250,242203,242205,242265,
       237701,237730,237799,237750,237703,237705,237707,
       236901,236930,236999,236940,236950,236903,236907,236908,236998,
       234701,234730]
print("%-8s %-6s %-6s %-6s" % ("id","OLDen","NEWlen","CURlen"))
for sid in ids:
    o = to["dict"][bo[sid][0]]["end"]-to["dict"][bo[sid][0]]["off"] if sid in bo else None
    n = tn["dict"][bn[sid][0]]["end"]-tn["dict"][bn[sid][0]]["off"] if sid in bn else None
    c = tc["dict"][bc[sid][0]]["end"]-tc["dict"][bc[sid][0]]["off"] if sid in bc else None
    flag = "" if (o is None and c==n) or (o==c) else "  <-- MISMATCH"
    print("%-8d %-6s %-6s %-6s%s" % (sid, o, n, c, flag))
