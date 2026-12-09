
# -*- coding: utf-8 -*-
import re, os
p = r"D:\Yx\WOR\WOR_Offline\il2cpp154\global-metadata.dat"
if not os.path.exists(p):
    cands = []
    for root,dirs,files in os.walk(r"D:\Yx\WOR\WOR_Offline"):
        for f in files:
            if f.lower()=="global-metadata.dat":
                cands.append(os.path.join(root,f))
    print("cands", cands)
    p = cands[0] if cands else None
print("using", p)
data = open(p,'rb').read()
print("size", len(data))
for pat in (b"m_mSkillDesc", b"m_mHeroDesignation", b"Unit_", b"Skill_", b"GetLanguageValue"):
    hits=[]; i=0
    while True:
        i=data.find(pat,i)
        if i<0: break
        hits.append(i); i+=1
        if len(hits)>5: break
    print(pat, len(hits), hits[:5])
