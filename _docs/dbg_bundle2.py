# -*- coding: utf-8 -*-
import os, sys, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\Watcher of Realms_Data\StreamingAssets'
k = r'Art\FogOfWarBigMapPlane.unity3d'
for tag, root in (('OLD', OLD), ('NEW', NEW)):
    p = os.path.join(root, k)
    env = UnityPy.load(p)
    objs = list(env.objects)
    print('===', tag, 'size', os.path.getsize(p), 'objects', len(objs))
    for o in objs:
        try: raw = o.get_raw_data()
        except Exception: raw = b''
        print('  ', o.type.name, len(raw), hashlib.md5(raw).hexdigest()[:12])
