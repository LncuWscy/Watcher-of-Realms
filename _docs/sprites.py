# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
p = os.path.join(NEW, 'UI', 'Form_Login.unity3d')
env = UnityPy.load(p)
byid = {o.path_id: o for o in env.objects}
for o in env.objects:
    if o.type.name not in ('Sprite', 'Texture2D'):
        continue
    try:
        d = o.read()
    except Exception:
        continue
    print(o.type.name, o.path_id, repr(getattr(d, 'm_Name', None)))