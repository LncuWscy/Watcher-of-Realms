# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
env = UnityPy.load(os.path.join(OURS, 'Document', 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset':
        continue
    d = o.read()
    nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8', 'surrogateescape') if isinstance(sc, str) else bytes(sc)
lg = delim.parse_table(tabs['LoadingGroup'], name='LoadingGroup', decode=True)
print('rows', len(lg['rows']))
for i, r in enumerate(lg['rows'][:40]):
    print('  ', lg['dict'][i]['key'], r.get('m_GroupContent'))