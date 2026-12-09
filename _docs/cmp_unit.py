
# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim

def rows_of(p, name):
    t = delim.parse_table(open(p,"rb").read(), name=name)
    return t

for tag, p in (("OLD", r"D:\Yx\WOR\_docs\muf\Unit.bytes"),
               ("NEW154", r"D:\Yx\WOR\_docs\new154\muf\Unit.bytes")):
    t = rows_of(p, "Unit")
    d, rows = t["dict"], t["rows"]
    by = {}
    for i,e in enumerate(d): by.setdefault(e["key"][0], []).append(i)
    print("=====", tag, "rows", len(d), "fields", len(t["schema"]))
    for hid in (2369, 2380, 2439, 2422, 2377, 2347):
        idxs = by.get(hid, [])
        if not idxs:
            print("  ", hid, "MISSING")
            continue
        r = rows[idxs[0]]
        print("  ", hid, "prof", r.get("m_Profession"), "atktype", r.get("m_AtkType"), "quality", r.get("m_Quality"),
              "skills", r.get("m_HeroSkillLevelupList"), "notlv", r.get("m_HeroSkillNotLevelupList"),
              "talent", r.get("m_HeroTalent"), "skin", r.get("m_HeroAllSkin"), "skinId", r.get("m_SkinId"))
