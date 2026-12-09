# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\UI'
OUT = r'D:\Yx\WOR\_docs\target'
os.makedirs(OUT, exist_ok=True)
hits = []
for f in sorted(os.listdir(NEW)):
    if not f.endswith('.unity3d'):
        continue
    p = os.path.join(NEW, f)
    try:
        env = UnityPy.load(p)
    except Exception:
        continue
    for o in env.objects:
        if o.type.name != 'Texture2D':
            continue
        try:
            d = o.read()
            w = int(getattr(d, 'm_Width', 0))
            h = int(getattr(d, 'm_Height', 0))
        except Exception:
            continue
        if 1400 <= w <= 1650 and 600 <= h <= 780:
            nm = str(getattr(d, 'm_Name', '') or '')
            hits.append((f, nm, w, h))
print('hits', len(hits))
for x in hits: print(x)