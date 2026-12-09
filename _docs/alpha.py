# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Art'
OUT = r'D:\Yx\WOR\_docs\alpha'
os.makedirs(OUT, exist_ok=True)
f = 'fx_ui_stylize_dlc_loading_spine_pub.unity3d'
env = UnityPy.load(os.path.join(NEW, f))
for o in env.objects:
    if o.type.name != 'Texture2D':
        continue
    d = o.read()
    nm = str(getattr(d, 'm_Name', '') or '')
    img = d.image
    print(nm, img.mode, img.size)
    img.save(os.path.join(OUT, nm + '.png'))