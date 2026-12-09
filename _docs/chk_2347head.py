# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
sprites = set()
for f in sorted(os.listdir(os.path.join(SA, 'UI'))):
    if not f.endswith('.unity3d'): continue
    try: env = UnityPy.load(os.path.join(SA, 'UI', f))
    except Exception: continue
    for o in env.objects:
        if o.type.name != 'Sprite': continue
        try:
            d = o.read(); nm = str(getattr(d,'m_Name','') or '')
        except Exception: continue
        if nm: sprites.add(nm)
for w in ('HeroHead_2347','HeroHead_234711','HeroHead_2369','HeroHead_2366','HeroHead_2366_1'):
    print(w, w in sprites)