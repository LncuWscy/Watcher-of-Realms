# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import gacha

pools = gacha.pools()
names = sorted(set(str(v.get('name') or '') for v in pools.values()))
print("不同池名:", len(names))
for n in names:
    print("   ", n)
