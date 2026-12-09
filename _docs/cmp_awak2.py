
# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim

def load(p, name):
    t = delim.parse_table(open(p,"rb").read(), name=name)
    by = {}
    for i,e in enumerate(t["dict"]): by.setdefault(tuple(e["key"]), []).append(i)
    return t, by

for tbl in ("Awakening","HeroAdvanced","Advanced"):
    p = r"D:\Yx\WOR\_docs\muf\%s.bytes" % tbl
    try:
        t, by = load(p, tbl)
    except Exception as ex:
        print("ERR", tbl, ex); continue
    print("=====", tbl, "rows", len(t["dict"]), "reason", repr(t.get("reason"))[:50])
    print("   fields", [s["name"] for s in t["schema"]])
    for h in (2369, 2439, 2380, 2422, 2377):
        ks = [k for k in by if k[0]==h]
        ks.sort()
        print("   hero", h, "rows", len(ks))
        for k in ks[:2]:
            r = t["rows"][by[k][0]]
            print("      ", k, json.dumps({kk:vv for kk,vv in r.items() if not kk.startswith("m_m")}, ensure_ascii=False)[:400])
