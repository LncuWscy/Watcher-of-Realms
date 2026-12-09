
# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim

def load(p, name):
    t = delim.parse_table(open(p,"rb").read(), name=name)
    by = {}
    for i,e in enumerate(t["dict"]): by.setdefault(e["key"][0], []).append(i)
    return t, by

t, by = load(r"D:\Yx\WOR\_docs\muf\SkillLevelUp.bytes", "SkillLevelUp")
print("SkillLevelUp rows", len(t["dict"]), "fields", [s["name"] for s in t["schema"]])
groups = {
  "2439 Garroq": [243901,243903,243905,243907,243930,243940,243950,243999,243908,243960],
  "2377 Rokesh": [237701,237703,237705,237707,237730,237750,237799],
  "2380 Amelia": [238001,238003,238007,238008,238030,238033,238034,238050,238065,238099,238066,238075],
  "2422 Galloway":[242201,242203,242205,242212,242230,242250,242265,242299,242260],
  "2369 Serenity":[236901,236903,236907,236908,236930,236940,236950,236998,236999,236960],
  "2264 works": [226401,226402,226403,226404,226405],
}
for g, ids in groups.items():
    print("  ", g, {i: len(by.get(i,[])) for i in ids})
