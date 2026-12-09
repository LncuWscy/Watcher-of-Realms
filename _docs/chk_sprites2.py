# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
UI = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\UI'
want = set()
for b in (2366, 2346, 2371, 2439, 243911, 2380, 2377, 2901, 2902, 2903):
    want.add('HeroHead_%d' % b); want.add('HeroBust_%d' % b)
found = set()
for f in sorted(os.listdir(UI)):
    if not f.endswith('.unity3d'): continue
    if not ('Atlas_Hero' in f or 'HeroBust' in f or 'HeroHead' in f): continue
    try: env = UnityPy.load(os.path.join(UI, f))
    except Exception: continue
    for o in env.objects:
        if o.type.name != 'Sprite': continue
        try:
            d = o.read(); nm = str(getattr(d,'m_Name','') or '')
        except Exception: continue
        if nm in want: found.add(nm)
for w in sorted(want):
    print(' ', w, 'EXISTS' if w in found else 'MISSING')