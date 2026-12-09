
# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim

def load(p, name):
    t = delim.parse_table(open(p,"rb").read(), name=name)
    by = {}
    for i,e in enumerate(t["dict"]): by.setdefault(tuple(e["key"]), []).append(i)
    return t, by

for tag, p in (("CUR", r"D:\Yx\WOR\_docs\muf\Awakening.bytes"),
               ("NEW154", r"D:\Yx\WOR\_docs\new154\muf\Awakening.bytes"),
               ("OLDPRE", r"D:\Yx\WOR\_docs\muf.bak-pre154\Awakening.bytes")):
    t, by = load(p, "Awakening")
    print("=====", tag, "rows", len(t["dict"]), "fields", [s["name"] for s in t["schema"]][:12], "reason", repr(t.get("reason"))[:60])
    heroids = {}
    for k in by:
        heroids.setdefault(k[0], []).append(k[1])
    for h in (2369, 2439, 2380, 2422, 2377, 2347, 2264):
        print("   hero", h, "awakenings", sorted(heroids.get(h, [])))
