# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
for tag, base in (('NEW', NEW), ('OURS', OURS)):
    p = os.path.join(base, 'UI', 'Form_Login.unity3d')
    env = UnityPy.load(p)
    print('===', tag)
    for o in env.objects:
        if o.type.name != 'GameObject': continue
        try:
            d = o.read()
            nm = str(getattr(d, 'm_Name', '') or '')
        except Exception: continue
        print('   GO', repr(nm))