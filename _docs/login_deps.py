# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
for tag, base in (('OURS', OURS), ('NEW', NEW)):
    p = os.path.join(base, 'UI', 'Form_Login.unity3d')
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'AssetBundle':
            continue
        d = o.read()
        print('===', tag, getattr(d, 'm_Name', None))
        print('  deps', list(getattr(d, 'm_Dependencies', []) or []))