# -*- coding: utf-8 -*-
"""HeroHead_223711 = baseId 2237 的皮肤头像？核对。"""
import sys, os, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg, gacha

ICON = r"D:\Yx\WOR\_docs\gm_icons"
have = set(f[len('HeroHead_'):-4] for f in os.listdir(ICON)
           if f.startswith('HeroHead_') and f.endswith('.png'))

pools = gacha.pools()
bases = sorted(set(h[1] for h in (pools[40001].get('heroes') or [])))

def found(b):
    return str(b) in have or ('%d11' % b) in have

missing = [b for b in bases if not found(b)]
print("远古池 %d 个英雄，缺头像 %d 个：" % (len(bases), len(missing)))
print(missing)
print()
# 2237 是否在池里
print("2237 在远古池:", 2237 in bases)
if 2237 in bases:
    print("  2237 头像:", [x for x in have if x.startswith('2237')])
print()
# 2371 到底有没有自己的头像
print("2371 相关头像:", [x for x in have if '2371' in x])
print("237 相关头像:", [x for x in have if x.startswith('237')])
