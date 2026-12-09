# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
for f in (os.path.join(SA, 'UI', 'BG_OneYearLoginLoading.unity3d'),
          os.path.join(SA, 'Art', 'fx_ui_login_fire.unity3d')):
    print('===', os.path.basename(f))
    env = UnityPy.load(f)
    for o in env.objects:
        if o.type.name == 'AssetBundle':
            d = o.read()
            print('  AB', repr(getattr(d, 'm_Name', None)))
            for c in (getattr(d, 'm_Container', []) or []):
                print('    container', repr(c[0]), 'pid', c[1].asset.m_PathID, 'fid', c[1].asset.m_FileID)
            print('    deps', list(getattr(d, 'm_Dependencies', []) or []))
        elif o.type.name in ('Texture2D', 'Sprite'):
            d = o.read()
            print('  ', o.type.name, repr(getattr(d, 'm_Name', None)))