# -*- coding: utf-8 -*-
import os, sys, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
p = os.path.join(OURS, 'OfflineLogin')
if os.path.isdir(p):
    for f in sorted(os.listdir(p)):
        fp = os.path.join(p, f)
        print('OfflineLogin:', f, os.path.getsize(fp))
        try:
            env = UnityPy.load(fp)
            for o in env.objects:
                try:
                    d = o.read(); nm = str(getattr(d,'m_Name','') or '')
                except Exception: nm = ''
                if o.type.name in ('Texture2D','Sprite'):
                    print('    ', o.type.name, repr(nm))
        except Exception as e:
            print('    load err', e)
else:
    print('no OfflineLogin')