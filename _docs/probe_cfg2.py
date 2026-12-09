
# -*- coding: utf-8 -*-
import json
p = r"D:\Yx\WOR\WOR_Offline\server\cfg469.json"
d = json.load(open(p, encoding="utf-8"))
t = d["tables"]["Unit"]; hdr = t["hdr"]; U = t["rows"]
idx = {h:i for i,h in enumerate(hdr)}
ids = {2380,2439,2422,2377,2369,2347}
for r in U:
    if r[0] in ids:
        print("====", r[0])
        for k in ("m_Type","m_mName","m_mHeroDesignation","m_HeroSkillLevelupList","m_HeroSkillNotLevelupList","m_HeroTalent","m_AdvancedUnlock","m_HeroSkillRelationLevel","m_HeroAllSkin","m_SkinId"):
            if k in idx: print("   ", k, "=", json.dumps(r[idx[k]], ensure_ascii=False)[:250])
