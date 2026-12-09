# -*- coding: utf-8 -*-
"""列出远古池里的高稀有英雄，按 id 排序看谁可能是「白夫人」。
   白夫人 = 女性角色，可能是某个特定英雄的俗称。"""
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import gacha

pools = gacha.pools()
v = pools.get(40001)
heroes = v.get('heroes') or []
print("远古池 40001 英雄数:", len(heroes))

# 按品质(第3列)与权重分组
from collections import defaultdict
byq = defaultdict(list)
for h in heroes:
    item_id, base, quality, weight = h[0], h[1], h[2], h[3]
    byq[quality].append((base, weight))

for q in sorted(byq, reverse=True):
    print("  品质 %s: %d 个" % (q, len(byq[q])))
print()
print("== 全部 baseId（升序）==")
bases = sorted(h[1] for h in heroes)
print(bases)
