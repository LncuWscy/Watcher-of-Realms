# -*- coding: utf-8 -*-
import os, sys, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
for f in ('LoginSplash.unity3d','LoginEntry.unity3d'):
    print('===', f)
    for tag, base in (('OURS', OURS), ('NEW', NEW)):
        p = os.path.join(base, 'UI', f)
        env = UnityPy.load(p)
        print(' ', tag, os.path.getsize(p))
        for o in env.objects:
            try:
                d = o.read()
                nm = str(getattr(d, 'm_Name', '') or '')
            except Exception:
                nm = ''
            try: raw = o.get_raw_data()
            except Exception: raw = b''
            print('    ', o.type.name, nm, len(raw))