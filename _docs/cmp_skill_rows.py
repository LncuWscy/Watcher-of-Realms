
# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim
tu = delim.parse_table(open(r"D:\Yx\WOR\_docs\muf\Unit.bytes","rb").read(), name="Unit")
du, ru = tu["dict"], tu["rows"]
ubu = {}
for i,e in enumerate(du): ubu.setdefault(e["key"][0], []).append(i)
# find a normal hero: type1, name not masked, has skills
normal=[]
for hid, idxs in ubu.items():
    r = ru[idxs[0]]
    nm = r.get("m_mName")
    if r.get("m_Type")==1 and nm and isinstance(nm,str) and nm and not set(nm)<=set("*") and r.get("m_HeroSkillLevelupList"):
        normal.append((hid, nm))
print("normal heroes:", len(normal), normal[:5])
ts = delim.parse_table(open(r"D:\Yx\WOR\_docs\muf\Skill.bytes","rb").read(), name="Skill")
ds, rs = ts["dict"], ts["rows"]
sby = {}
for i,e in enumerate(ds): sby.setdefault(e["key"][0], []).append(i)

hid = normal[0][0]
print("sample hero", hid, normal[0][1], ru[ubu[hid][0]]["m_HeroSkillLevelupList"])
for sid in ru[ubu[hid][0]]["m_HeroSkillLevelupList"][:2]:
    i = sby[sid][0]
    print("== NORMAL", sid)
    print(json.dumps(rs[i], ensure_ascii=False)[:1600])
for sid in (238001, 238030, 243901, 243930, 242201, 237701):
    i = sby[sid][0]
    print("== BROKEN", sid)
    print(json.dumps(rs[i], ensure_ascii=False)[:1600])
