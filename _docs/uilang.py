# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
env = UnityPy.load(os.path.join(OURS, 'Document', 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
t = delim.parse_table(tabs['UILanguage'], name='UILanguage', decode=False)
keys = [e['key'][0] for e in t['dict']]
for k in keys:
    if any(x in k for x in ('Loading', 'Splash', 'LoginLoading')):
        print(' ', k)