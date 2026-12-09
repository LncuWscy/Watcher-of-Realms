# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def sprites(p):
    env = UnityPy.load(p)
    out = set()
    for o in env.objects:
        if o.type.name != 'Sprite': continue
        try:
            d = o.read(); nm = str(getattr(d,'m_Name','') or '')
        except Exception: continue
        if nm: out.add(nm)
    return out
rel = r'UI\Atlas_HeroCard_Part.unity3d'
a = sprites(os.path.join(r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets', rel))
b = sprites(os.path.join(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets', rel))
print('ours', len(a), 'new', len(b))
print('only in ours', len(a-b), sorted(a-b)[:10])
print('only in new', len(b-a), sorted(b-a)[:20])