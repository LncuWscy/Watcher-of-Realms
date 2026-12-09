# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
OUT = r'D:\Yx\WOR\_docs\texout3'
os.makedirs(OUT, exist_ok=True)
cands = [f for f in os.listdir(os.path.join(OURS, 'UI')) if 'assassin' in f.lower() or 'oneyear' in f.lower()]
print('candidates', cands)
for f in cands:
    for tag, base in (('OURS', OURS), ('NEW', NEW)):
        p = os.path.join(base, 'UI', f)
        if not os.path.exists(p):
            print(' ', tag, f, 'missing')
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
            fn = '%s_%s_%s.png' % (f[:-8], tag, nm)
            img.save(os.path.join(OUT, fn))
            print('saved', fn, img.size)