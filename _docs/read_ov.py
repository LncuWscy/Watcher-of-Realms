
# -*- coding: utf-8 -*-
import json, io
p = r"D:\Yx\WOR\_docs\fastidious\hero_overrides.json"
raw = open(p, "rb").read()
print("bytes", len(raw), "bom", raw[:4])
d = json.loads(raw.decode("utf-8"))
print("keys", list(d.keys()))
for hid, h in d["heroes"].items():
    print("=====", hid, h.get("name_cn"), h.get("name_en"), "|", h.get("title_cn"), h.get("title_en"))
    for k in h:
        if k in ("skills","artifacts","awakenings","awakening"): 
            print("   ", k, "count", len(h[k]))
    print("   other fields:", [k for k in h if k not in ("skills","artifacts")])
