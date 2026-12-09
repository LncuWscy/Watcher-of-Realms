# -*- coding: utf-8 -*-
"""全局检查：远古池里有多少英雄的 m_HeroAllSkin 在 Skin 表里查不到。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg, gacha

skins = hero_cfg._rows('Skin')
print("Skin 字段:", sorted(skins[0].keys())[:12])
skin_ids = set()
for r in skins:
    for k in ('m_ID','ID','m_SkinId','m_SkinID'):
        v = r.get(k)
        if v:
            skin_ids.add(int(v)); break
print("Skin 表里的 id 数:", len(skin_ids))
print()

pools = gacha.pools()
bases = sorted(set(h[1] for h in (pools[40001].get('heroes') or [])))
units = hero_cfg._unit()

bad = []
for b in bases:
    u = units.get(b) or {}
    for sid in (u.get('m_HeroAllSkin') or []):
        if int(sid) not in skin_ids:
            bad.append((b, int(sid)))
print("远古池里 皮肤查不到的:", len(bad))
for x in bad[:30]:
    print("   base=%s skin=%s" % x)
print()
print("涉及英雄数:", len(set(b for b, s in bad)))
