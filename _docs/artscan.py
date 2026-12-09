# -*- coding: utf-8 -*-
import os, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Art'
hits = []
for f in sorted(os.listdir(NEW)):
    if not f.endswith('.unity3d'):
        continue
    p = os.path.join(NEW, f)
    try:
        if os.path.getsize(p) < 300000:
            continue
        env = UnityPy.load(p)
    except Exception:
        continue
    for o in env.objects:
        if o.type.name != 'Texture2D':
            continue
        try:
            d = o.read()
            w = int(getattr(d, 'm_Width', 0)); h = int(getattr(d, 'm_Height', 0))
        except Exception:
            continue
        if w >= 1800 and h >= 800 and h < 1200:
            hits.append((f, str(getattr(d, 'm_Name', '')), w, h))
print('hits', len(hits))
for x in hits: print(x)