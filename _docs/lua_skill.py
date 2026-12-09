
# -*- coding: utf-8 -*-
import io, re, json
p = r"D:\Yx\WOR\_tools\global54_localization.lua"
src = io.open(p, encoding="utf-8", errors="replace").read()
# extract Skill block
i = src.find('["Skill"]=')
j = src.find('["BUFFAttribute"]=')
blk = src[i:j]
print("Skill block len", len(blk))
for hid in ("2369","2347"):
    k = blk.find('["%s"]' % hid)
    print("--- Skill entry", hid, "at", k)
    if k>=0:
        print(blk[k:k+900].replace("\\231","~231")[:900])
print("=== Unit block head")
u0 = src.find('["Unit"]='); u1 = src.find('["Skill"]=')
print(src[u0:u0+1200])
