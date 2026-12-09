# -*- coding: utf-8 -*-
import os, sys, json, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
targets = ['HeroHead_243911','HeroHead_2439','HeroHead_2380','HeroHead_2377','HeroBust_243911','HeroBust_2380']
found = {}
UI = os.path.join(SA, 'UI')
files = [f for f in os.listdir(UI) if f.endswith('.unity3d')]
print('UI bundles', len(files))
cand = [f for f in files if 'HeroHead' in f or 'Head' in f or 'HeroBust' in f]
print('head/bust bundles', len(cand), cand[:12])
for f in cand:
    p = os.path.join(UI, f)
    try:
        env = UnityPy.load(p)
    except Exception as e:
        continue
    for o in env.objects:
        if o.type.name != 'Sprite': continue
        try:
            d = o.read()
            nm = str(getattr(d, 'm_Name', '') or '')
        except Exception:
            continue
        for t in targets:
            if nm == t:
                found.setdefault(t, []).append(f)
print()
for t in targets:
    print(t, '->', found.get(t, 'NOT FOUND'))