
# -*- coding: utf-8 -*-
import json
p = r"D:\Yx\WOR\WOR_Offline\il2cpp154\stringliteral.json"
d = json.load(open(p, encoding="utf-8"))
vals = [x["value"] for x in d]
cands = [v for v in vals if ("Skill" in v or "Buff" in v or "Awaken" in v) and len(v) < 60]
for v in sorted(set(cands))[:80]:
    print(repr(v))
print("---- 含 m_ 的格式串")
for v in sorted(set(x for x in vals if x.startswith("m_") or "_{0}" in x or "_{1}" in x))[:60]:
    print(repr(v))
