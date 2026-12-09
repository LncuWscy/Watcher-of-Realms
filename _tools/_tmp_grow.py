# -*- coding: utf-8 -*-
"""统计：远古池 261 个英雄里多少个缺 Growing，以及缺 Growing 会怎样。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg, gacha

rows = hero_cfg._rows('Growing')
print("Growing 表行数:", len(rows))
print("字段:", sorted(rows[0].keys())[:15])
have = set()
for r in rows:
    for k in ('m_BaseId','BaseId','ID','m_ID'):
        v = r.get(k)
        if v: have.add(int(v)); break
print("有 Growing 的 baseId 数:", len(have))

pools = gacha.pools()
heroes = pools[40001].get('heroes') or []
bases = sorted(set(h[1] for h in heroes))
missing = [b for b in bases if b not in have]
print()
print("远古池缺 Growing 的:", len(missing))
print(missing)
