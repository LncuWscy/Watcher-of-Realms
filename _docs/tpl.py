
# -*- coding: utf-8 -*-
import json, re
p = r"D:\Yx\WOR\WOR_Offline\il2cpp154\stringliteral.json"
d = json.load(open(p, encoding="utf-8"))
vals = sorted(set(x["value"] for x in d))
pat = re.compile(r'^[A-Za-z][A-Za-z0-9]*_m[A-Za-z0-9]+_$')
hits = [v for v in vals if pat.match(v)]
print("template count", len(hits))
for v in hits: print(repr(v))
print("--- also endsWith _ only")
for v in vals:
    if v.endswith('_') and ('Skill' in v or 'Awaken' in v or 'Talent' in v or 'HeroInfo' in v or 'HeroStory' in v):
        print(repr(v))
