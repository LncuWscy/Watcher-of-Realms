
# -*- coding: utf-8 -*-
import json
p = r"D:\Yx\WOR\_docs\fastidious\hero_overrides.json"
d = json.loads(open(p,"rb").read().decode("utf-8"))
print("detail keys:", list(d.get("detail",{}).keys())[:10] if isinstance(d.get("detail"),dict) else type(d.get("detail")))
det = d.get("detail")
if isinstance(det, dict):
    for k,v in list(det.items())[:3]:
        print("---", k, type(v))
        print(json.dumps(v, ensure_ascii=False)[:1200])
print("zh_note:", d.get("_zh_note"))
