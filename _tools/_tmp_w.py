# -*- coding: utf-8 -*-
"""查 2371 在远古池里的权重。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import gacha

pools = gacha.pools()
heroes = pools[40001].get('heroes') or []
h2371 = [h for h in heroes if h[1] == 2371]
print("2371 在池里的条目:", h2371)
print()
# 全部权重分布
ws = {}
for h in heroes:
    item_id, base, q, w = h[0], h[1], h[2], h[3]
    ws.setdefault(w, []).append(base)
print("权重分组:")
for w in sorted(ws, key=lambda x: -x):
    print("   权重 %-5s 英雄数 %-4d 例: %s" % (w, len(ws[w]), ws[w][:5]))
print()
# 0 权重的
zero = [b for b in ws.get(0, [])]
print("权重 0 的英雄数:", len(zero))
print("其中 2371:", 2371 in zero)
