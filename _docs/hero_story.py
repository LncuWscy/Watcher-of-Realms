# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
BASE = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
env = UnityPy.load(os.path.join(BASE, 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d,'m_Name',''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
t = delim.parse_table(tabs['HeroStory'], name='HeroStory', decode=True)
print('HeroStory hdr', [f['name'] for f in t['schema']])
keys = [t['dict'][i]['key'] for i in range(len(t['rows']))]
for i, r in enumerate(t['rows']):
    if keys[i][0] in (2377, 2380, 2422, 2439, 2901, 2902, 2903):
        print(keys[i], {k: v for k, v in r.items() if isinstance(v, str) and v})