# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\UI'
OUT = r'D:\Yx\WOR\_docs\allbg'
os.makedirs(OUT, exist_ok=True)
n = 0
files = [f for f in sorted(os.listdir(NEW)) if f.endswith('.unity3d')]
print('total', len(files))
for f in files:
    p = os.path.join(NEW, f)
    try:
        if os.path.getsize(p) < 500000:
            continue
    except OSError:
        continue
    try:
        env = UnityPy.load(p)
    except Exception:
        continue
    for o in env.objects:
        if o.type.name != 'Texture2D':
            continue
        try:
            d = o.read()
            img = d.image
        except Exception:
            continue
        if img.width < 1200 or img.height < 500:
            continue
        img.save(os.path.join(OUT, f[:-8] + '.png'))
        n += 1
        break
print('exported', n)