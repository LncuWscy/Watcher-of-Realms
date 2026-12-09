# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Art'
p = os.path.join(NEW, 'fx_ui_stylize_dlc_loading_spine_pub.unity3d')
env = UnityPy.load(p)
for o in env.objects:
    if o.type.name != 'TextAsset':
        continue
    d = o.read()
    nm = str(getattr(d, 'm_Name', ''))
    if not nm.endswith('.atlas'):
        continue
    sc = d.m_Script
    txt = sc if isinstance(sc, str) else bytes(sc).decode('utf-8', 'replace')
    print('===', nm, len(txt))
    print(txt[:1200])
    print('...')