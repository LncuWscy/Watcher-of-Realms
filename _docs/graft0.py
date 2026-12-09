# -*- coding: utf-8 -*-
import os, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Art'
for f in ('fx_ui_login_fire.unity3d', 'fx_ui_stylize_dlc_loading_spine_pub.unity3d'):
    p = os.path.join(OURS, f)
    print('===', f, os.path.getsize(p))
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name == 'AssetBundle':
            d = o.read()
            print('  AB name', getattr(d, 'm_Name', None))
            for c in (getattr(d, 'm_Container', []) or []):
                print('    container', c[0], 'pathid', c[1].asset.m_PathID, 'fileid', c[1].asset.m_FileID)
            print('    deps', list(getattr(d, 'm_Dependencies', []) or []))
        elif o.type.name == 'GameObject':
            d = o.read()
            nm = str(getattr(d, 'm_Name', '') or '')
            print('  GO', o.path_id, repr(nm))