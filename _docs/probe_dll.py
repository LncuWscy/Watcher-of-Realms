
# -*- coding: utf-8 -*-
import re
p = r"D:\Yx\WOR\GameAssembly.dll"
data = open(p,'rb').read()
print("size", len(data))
def find(pat, limit=20):
    b = pat.encode()
    out=[]
    i=0
    while True:
        i = data.find(b, i)
        if i<0: break
        out.append(i)
        i+=1
        if len(out)>=limit: break
    return out
for pat in ("m_mSkillDesc","m_mSkillName","_m_mSkillDesc","Skill_%d","m_mHeroDesignation"):
    hits = find(pat)
    print(pat, len(hits), hits[:5])
