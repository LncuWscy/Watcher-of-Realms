# -*- coding: utf-8 -*-
import os, sys, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
# init.unity3d 是启动入口包，先看它
for tag, base in (('OURS', OURS), ('NEW', NEW)):
    p = os.path.join(base, 'init.unity3d')
    print('===', tag, 'init.unity3d', os.path.getsize(p))
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name not in ('Texture2D','Sprite','GameObject'): continue
        try:
            d = o.read(); nm = str(getattr(d,'m_Name','') or '')
        except Exception: continue
        print('   ', o.type.name, repr(nm))