# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
UI = os.path.join(SA, 'UI')
files = [f for f in os.listdir(UI) if f.endswith('.unity3d')]
atlas = [f for f in files if f.startswith('Atlas_Hero') or 'HeroHead' in f]
print('atlas candidates', len(atlas))
for f in sorted(atlas)[:20]: print('  ', f)
print()
# 逐个 atlas 找 sprite 名字里带 2439 / 2380 的
hits = {}
for f in atlas:
    p = os.path.join(UI, f)
    try: env = UnityPy.load(p)
    except Exception: continue
    for o in env.objects:
        if o.type.name != 'Sprite': continue
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
        except Exception: continue
        if '2439' in nm or '2380' in nm or '2377' in nm:
            hits.setdefault(f, []).append(nm)
for f, nms in hits.items():
    print(f, nms[:8])