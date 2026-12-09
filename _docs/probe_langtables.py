
# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim
for name in ("UILanguage","MultiLanguage","LanguageEnumMap","MultiLanguagelimit","AllLanguageTemplete"):
    p = r"D:\Yx\WOR\_docs\muf\%s.bytes" % name
    t = delim.parse_table(open(p,"rb").read(), name=name)
    print("=====", name, "rows", len(t.get("rows") or []), "reason", repr(t.get("reason"))[:80], "pool", len(t.get("pool") or []))
    if t.get("schema"):
        print("   fields:", [s["name"] for s in t["schema"]])
    rows = t.get("rows") or []
    for r in rows[:3]:
        print("   ", json.dumps(r, ensure_ascii=False)[:300])
