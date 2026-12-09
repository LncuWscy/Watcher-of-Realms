# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
UI = os.path.join(SA, 'UI')
files = [f for f in os.listdir(UI) if f.endswith('.unity3d')]
hits = {}
for f in files:
    p = os.path.join(UI, f)
    try: env = UnityPy.load(p)
    except Exception: continue
    for o in env.objects:
        if o.type.name != 'Sprite': continue
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
        except Exception: continue
        if nm in ('HeroHead_243911','HeroHead_2439','HeroHead_2439_1','HeroHead_24391'):
            hits.setdefault(f, []).append(nm)
for f, n in hits.items(): print(f, n)
print('--- done ---')