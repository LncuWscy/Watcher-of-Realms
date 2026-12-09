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
ls = delim.parse_table(tabs['LoadingSet'], name='LoadingSet', decode=True)
idx = {ls['dict'][i]['key'][0]: r for i, r in enumerate(ls['rows'])}
for k in (100, 101, 103, 105, 106, 107, 108, 109, 110, 111, 112, 114, 116, 117, 119, 120, 121, 122, 123, 125, 126):
    r = idx.get(k) or {}
    print('%4d  %-46s type=%s logo=%s' % (k, r.get('m_LoadingContent'), r.get('m_LoadingTextType'), r.get('m_ShowLogo')))