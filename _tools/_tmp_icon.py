# -*- coding: utf-8 -*-
"""检查远古池 261 个英雄的头像资源是否齐全。"""
import sys, os, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import gacha

ICON = r"D:\Yx\WOR\_docs\gm_icons"
pools = gacha.pools()
heroes = pools[40001].get('heroes') or []
bases = sorted(set(h[1] for h in heroes))
print("英雄数:", len(bases))

have = set()
for fn in os.listdir(ICON):
    if fn.startswith('HeroHead_') and fn.endswith('.png'):
        have.add(fn[len('HeroHead_'):-4])

missing = [b for b in bases if str(b) not in have]
print("缺头像:", len(missing))
print(missing)
print()
# 看索引 json 里有没有
idx = os.path.join(ICON, '.index.json')
if os.path.isfile(idx):
    d = json.load(open(idx, encoding='utf-8'))
    keys = set(str(k) for k in (d.keys() if isinstance(d, dict) else []))
    miss2 = [b for b in bases if ('HeroHead_%s' % b) not in keys and str(b) not in keys]
    print("索引里缺:", len(miss2))
    print(miss2[:40])
