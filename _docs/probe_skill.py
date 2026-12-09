
# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim
t = delim.parse_table(open(r"D:\Yx\WOR\_docs\muf\Skill.bytes","rb").read(), name="Skill")
d = t["dict"]; rows = t["rows"]
print("dict", len(d), "rows", len(rows))
# rows align with dict order? check
print(d[0]["key"], rows[0]["m_script"])
byid = {}
for i,e in enumerate(d):
    byid.setdefault(e["key"][0], []).append(i)
want = [238003,238007,238008,238001,238065,238030,238033,238034,238099,238050,
        243903,243905,243907,243901,243930,243999,243908,243940,243950,
        242203,242205,242201,242230,242212,242299,242250,
        237703,237705,237707,237701,237730,237799,237750,
        236903,236907,236908,236901,236998,236930,236999,236940,236950]
miss=[w for w in want if w not in byid]
print("missing:", miss)
for w in want[:4]:
    for i in byid.get(w,[])[:2]:
        r = rows[i]
        print(w, d[i]["key"], "|", r.get("m_mSkillName"), "|", (r.get("m_mSkillDesc") or "")[:60], "|", r.get("m_script"))
