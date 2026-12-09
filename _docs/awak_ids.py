
# -*- coding: utf-8 -*-
import sys, struct, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim
t = delim.parse_table(open(r"D:\Yx\WOR\_docs\muf\Awakening.bytes","rb").read(), name="Awakening")
by = {}
for i,e in enumerate(t["dict"]): by.setdefault(tuple(e["key"]), []).append(i)
for hid in (2439, 2377, 2380, 2422, 2369):
    print("=== hero", hid)
    for lv in range(1,6):
        k = (hid, lv)
        if k in by:
            r = t["rows"][by[k][0]]
            print("   awaken", lv, "skill", r.get("m_SkillID"), "enhance", r.get("m_EnhanceSkillID"),
                  "icon", r.get("m_PersonalizedIcon"))
