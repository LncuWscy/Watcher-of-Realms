
# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim

def load(p, name):
    t = delim.parse_table(open(p,"rb").read(), name=name)
    by = {}
    for i,e in enumerate(t["dict"]): by.setdefault(e["key"][0], set()).add(e["key"][1] if len(e["key"])>1 else None)
    return t, by

for tag,p in (("CUR", r"D:\Yx\WOR\_docs\muf\Skill.bytes"),
              ("OLD", r"D:\Yx\WOR\_docs\muf.bak-pre154\Skill.bytes"),
              ("NEW", r"D:\Yx\WOR\_docs\new154\muf\Skill.bytes")):
    t, by = load(p, "Skill")
    print("=====", tag)
    groups = {
      "Garroq 2439": [243901,243903,243905,243907,243908,243930,243940,243950,243999],
      "Rokesh 2377": [237701,237703,237705,237707,237730,237750,237799],
      "Amelia 2380": [238001,238003,238007,238008,238030,238033,238034,238050,238065,238099],
      "Galloway 2422": [242201,242203,242205,242212,242230,242250,242265,242299],
      "Serenity 2369": [236901,236903,236907,236908,236930,236940,236950,236998,236999],
      "2264 (works)": [226401,226402,226403,226404,226405],
    }
    for g, ids in groups.items():
        parts = []
        for i in ids:
            lv = by.get(i)
            parts.append("%d:%s" % (i, (sorted(x for x in lv if x is not None) if lv else "MISSING")))
        print("  ", g, " | ".join(parts))
