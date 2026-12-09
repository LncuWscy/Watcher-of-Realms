# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def scan(UI, want):
    found = set()
    for f in sorted(os.listdir(UI)):
        if not f.endswith('.unity3d'): continue
        if not ('Atlas_Hero' in f or 'HeroBust' in f or 'HeroHead' in f or 'Atlas_Role' in f): continue
        try: env = UnityPy.load(os.path.join(UI, f))
        except Exception: continue
        for o in env.objects:
            if o.type.name != 'Sprite': continue
            try:
                d = o.read(); nm = str(getattr(d,'m_Name','') or '')
            except Exception: continue
            if nm in want: found.add((nm, f))
    return found
want = {'HeroBust_2439','HeroHead_2439','HeroBust_243911','HeroHead_243911'}
ours = scan(r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\UI', want)
new = scan(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\UI', want)
print('OURS', sorted(ours))
print('NEW ', sorted(new))