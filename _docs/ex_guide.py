# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
OUT = r'D:\Yx\WOR\_docs\texout4'
os.makedirs(OUT, exist_ok=True)
fs = [f for f in os.listdir(os.path.join(OURS, 'UI')) if f.startswith('Loading_Guide_')]
print('files', fs)
for f in fs:
    p = os.path.join(OURS, 'UI', f)
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'Texture2D':
            continue
        d = o.read()
        nm = str(getattr(d, 'm_Name', '') or '')
        try:
            img = d.image
        except Exception:
            continue
        fn = nm + '.png'
        img.save(os.path.join(OUT, fn))
        print('saved', fn, img.size)