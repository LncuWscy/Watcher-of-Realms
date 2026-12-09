# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
for f in (os.path.join(SA, 'UI', 'BG_OneYearLoginLoading.unity3d'),
          os.path.join(SA, 'Art', 'fx_ui_login_fire.unity3d')):
    print('===', os.path.basename(f), os.path.getsize(f))
    try:
        env = UnityPy.load(f)
    except Exception as e:
        print('  LOAD FAIL', e); continue
    for o in env.objects:
        if o.type.name == 'AssetBundle':
            d = o.read()
            print('  AB', repr(getattr(d, 'm_Name', None)), 'deps', list(getattr(d, 'm_Dependencies', []) or []))
            for c in (getattr(d, 'm_Container', []) or []):
                print('    ', repr(c[0]))
        elif o.type.name == 'Texture2D':
            d = o.read()
            try:
                print('  TEX', repr(getattr(d,'m_Name',None)), d.image.size, d.image.mode)
            except Exception as e:
                print('  TEX', repr(getattr(d,'m_Name',None)), 'image err', e)