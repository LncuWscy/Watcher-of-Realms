# -*- coding: utf-8 -*-
"""用正确规则检查：HeroHead_<2+baseId+11> 或 HeroHead_<baseId>。"""
import sys, os, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import gacha

ICON = r"D:\Yx\WOR\_docs\gm_icons"
have = set()
for fn in os.listdir(ICON):
    if fn.startswith('HeroHead_') and fn.endswith('.png'):
        have.add(fn[len('HeroHead_'):-4])

def icon_names(base):
    return ['HeroHead_%d' % base,
            'HeroHead_2%d11' % base,
            'HeroHead_2%d' % base,
            'HeroHead_%d11' % base]

pools = gacha.pools()
bases = sorted(set(h[1] for h in (pools[40001].get('heroes') or [])))
missing = []
for b in bases:
    cands = icon_names(b)
    if not any(c in have for c in cands):
        missing.append((b, cands))
print("英雄数:", len(bases))
print("按新规则缺头像:", len(missing))
for b, c in missing[:20]:
    print("   base=%s 试过 %s" % (b, c))
