
# -*- coding: utf-8 -*-
import json, io
p = r"D:\Yx\WOR\_docs\fastidious\hero_overrides.json"
d = json.loads(open(p,"rb").read().decode("utf-8"))
h = d["heroes"]["2439"]
print("keys:", list(h.keys()))
print(json.dumps(h["skills"], ensure_ascii=False, indent=1)[:3000])
