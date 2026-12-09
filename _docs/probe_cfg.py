
import json
p = r"D:\Yx\WOR\WOR_Offline\server\cfg469.json"
d = json.load(open(p, encoding="utf-8"))
t = d["tables"]
print(len(t), type(t))
ks = list(t.keys())
print(ks[:40])
for n in ("Unit","Skill","Awakening","HeroAdvanced"):
    if n in t:
        v = t[n]
        print("==", n, type(v), len(v))
        if isinstance(v, dict):
            k2 = list(v.keys())[:3]
            print(k2)
            print(json.dumps(v[k2[0]], ensure_ascii=False)[:1200])
