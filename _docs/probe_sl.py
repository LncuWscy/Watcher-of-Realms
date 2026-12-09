
# -*- coding: utf-8 -*-
import json
p = r"D:\Yx\WOR\WOR_Offline\il2cpp154\stringliteral.json"
d = json.load(open(p, encoding="utf-8"))
vals = [x["value"] for x in d]
print("total", len(vals))
mm = [v for v in vals if v.startswith("m_m")]
print("m_m prefix:", len(mm), mm[:20])
fmt = [v for v in vals if "{" in v and "}" in v and len(v)<40]
print("fmt-like", len(fmt), fmt[:30])
