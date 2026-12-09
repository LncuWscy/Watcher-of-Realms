# -*- coding: utf-8 -*-
import os, sys, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
f = 'BG_DesertMap_Loading_01.unity3d'
for tag, base in (('OURS', OURS), ('NEW', NEW)):
    p = os.path.join(base, 'UI', f)
    print('===', tag, os.path.getsize(p))
    env = UnityPy.load(p)
    for o in env.objects:
        try:
            d = o.read(); nm = str(getattr(d,'m_Name','') or '')
        except Exception: nm = ''
        if o.type.name in ('Texture2D','Sprite'):
            raw = o.get_raw_data()
            print('   ', o.type.name, repr(nm), len(raw), hashlib.md5(raw).hexdigest()[:10])