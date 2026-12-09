# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\UI'
# 收集所有 HeroHead_* / HeroBust_* sprite 名
names = set()
for f in sorted(os.listdir(SA)):
    if not f.endswith('.unity3d'): continue
    if not ('Atlas_Hero' in f or 'HeroBust' in f or 'HeroHead' in f): continue
    try: env = UnityPy.load(os.path.join(SA, f))
    except Exception: continue
    for o in env.objects:
        if o.type.name != 'Sprite': continue
        try:
            d = o.read(); nm = str(getattr(d,'m_Name','') or '')
        except Exception: continue
        if nm.startswith('HeroHead_') or nm.startswith('HeroBust_'):
            names.add(nm)
print('total head/bust sprites', len(names))
want = ['HeroHead_2901','HeroHead_2902','HeroHead_2903','HeroHead_2904','HeroHead_2905','HeroHead_2906',
        'HeroHead_2439','HeroHead_243911','HeroHead_2380','HeroHead_2377','HeroHead_2346','HeroHead_2371']
for w in want:
    print(' ', w, 'EXISTS' if w in names else 'MISSING')