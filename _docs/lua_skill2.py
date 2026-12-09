
# -*- coding: utf-8 -*-
import io, re
p = r"D:\Yx\WOR\_tools\global54_localization.lua"
src = io.open(p, encoding="utf-8", errors="replace").read()
i = src.find('["Skill"]='); j = src.find('["BUFFAttribute"]=')
blk = src[i:j]
print("block head:", blk[:400])
print()
for sid in ("236901","236903","236930","234701","243901","238001","100101"):
    k = blk.find('["%s:' % sid)
    print(sid, "at", k, (blk[k:k+200] if k>=0 else ""))
