# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
for tag, base in (('OURS', OURS), ('NEW', NEW)):
    p = os.path.join(base, 'UI', 'Form_Login.unity3d')
    env = UnityPy.load(p)
    af = list(env.files.values())[0]
    ext = [e.path for e in getattr(af, 'externals', [])]
    print('===', tag, 'externals', len(ext))
    for i, e in enumerate(ext):
        print('   [%d] %s' % (i, e))