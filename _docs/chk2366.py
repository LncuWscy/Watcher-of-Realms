# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
UI = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\UI'
p = os.path.join(UI, 'Atlas_HeroCard_Part.unity3d')
env = UnityPy.load(p)
names = set()
for o in env.objects:
    if o.type.name != 'Sprite': continue
    try:
        d = o.read(); nm = str(getattr(d,'m_Name','') or '')
    except Exception: continue
    if nm: names.add(nm)
print('sprites in atlas', len(names))
for w in ('HeroHead_2366','HeroHead_2371','HeroHead_237111','HeroHead_23710','HeroHead_2439'):
    print(' ', w, w in names)