# -*- coding: utf-8 -*-
import os, sys, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\Watcher of Realms_Data\StreamingAssets'
k = r'Art\FogOfWarBigMapPlane.unity3d'
for tag, root in (('OLD', OLD), ('NEW', NEW)):
    env = UnityPy.load(os.path.join(root, k))
    print('===', tag)
    for o in env.objects:
        try:
            raw = o.get_raw_data()
        except Exception as e:
            raw = b''
        print('  ', o.type.name, len(raw), hashlib.md5(raw).hexdigest()[:12])
    print('   assets', list(env.assets)[0].name if list(env.assets) else None)
