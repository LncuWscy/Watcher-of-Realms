# -*- coding: utf-8 -*-
"""验证：m_HeroAllSkin 里指向不存在皮肤的英雄，是否就是黑屏元凶。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg, gacha

skins = hero_cfg._rows('Skin')
skin_ids = set()
for r in skins:
    for k in ('m_ID','ID','m_SkinId','m_SkinID'):
        v = r.get(k)
        if v: skin_ids.add(int(v)); break

units = hero_cfg._unit()
pools = gacha.pools()
bases = sorted(set(h[1] for h in (pools[40001].get('heroes') or [])))

# 只统计「默认皮肤」(xxx100) 缺失的
bad_default = []
for b in bases:
    u = units.get(b) or {}
    allsk = [int(x) for x in (u.get('m_HeroAllSkin') or [])]
    defaults = [s for s in allsk if s % 100 == 0]
    miss = [s for s in defaults if s not in skin_ids]
    if miss:
        bad_default.append((b, miss))

print("远古池英雄:", len(bases))
print("默认皮肤(xxx100)缺失的:", len(bad_default))
for x in bad_default:
    print("   base=%s 缺 %s" % x)
