
# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim
t = delim.parse_table(open(r"D:\Yx\WOR\_docs\muf\Skill.bytes","rb").read(), name="Skill")
d, rows = t["dict"], t["rows"]
by = {}
for i,e in enumerate(d): by.setdefault(e["key"][0], []).append(i)
# find raw bytes: need the raw table again
raw = open(r"D:\Yx\WOR\_docs\muf\Skill.bytes","rb").read()
for sid in (234705, 236907, 243905, 238007, 242205, 237705):
    i = by[sid][0]; e = d[i]
    seg = raw[e["off"]:e["end"]]
    ints = [struct.unpack_from("<I", seg, k)[0] for k in range(0, len(seg)-3, 4)]
    big = [x for x in ints if 100_000_000 < x < 4_200_000_000]
    print(sid, "len", len(seg), "bigints", big[:10])
