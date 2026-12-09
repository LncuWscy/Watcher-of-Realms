# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
OUT = r'D:\Yx\WOR\_docs\texout2'
os.makedirs(OUT, exist_ok=True)
files = ['LoginEntry', 'LoginSplash', 'Panel_LoginTrailing']
for f in files:
    for tag, base in (('OURS', OURS), ('NEW', NEW)):
        p = os.path.join(base, 'UI', f + '.unity3d')
        if not os.path.exists(p):
            continue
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
            if img.width < 200:
                continue
            fn = '%s_%s_%s.png' % (f, tag, nm.replace('/', '_'))
            img.save(os.path.join(OUT, fn))
            print('saved', fn, img.size)