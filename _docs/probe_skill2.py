
# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim
t = delim.parse_table(open(r"D:\Yx\WOR\_docs\muf\Skill.bytes","rb").read(), name="Skill")
d, rows = t["dict"], t["rows"]
by = {}
for i,e in enumerate(d): by.setdefault(e["key"][0], []).append(i)
def show(sid):
    for i in by.get(sid, [])[:1]:
        r = rows[i]
        print("--", sid, "key", d[i]["key"], "len", d[i]["end"]-d[i]["off"])
        for k in ("m_script","m_Classify","m_Type","m_SkillIcon","m_SkillIcon_battle","m_SkillMedia","m_mBuffName","m_mSkillName","m_mSkillDesc","m_mSkillSimpleDesc","m_SkillSimpleFormula"):
            print("     ", k, "=", json.dumps(r.get(k), ensure_ascii=False)[:110])
for sid in (234701,234730,236901,236930,238001,238030,242201,242230,243901,243930,237701,237730):
    show(sid)
