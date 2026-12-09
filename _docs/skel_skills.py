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
sk = delim.parse_table(tabs['Skill'], name='Skill', decode=True)
ids = sorted({sk['dict'][i]['key'][0] for i in range(len(sk['rows']))})
for b in (2901, 2902, 2903, 2904, 2905, 2906):
    mine = [x for x in ids if str(x).startswith(str(b))]
    icons = []
    for i, r in enumerate(sk['rows']):
        if sk['dict'][i]['key'][0] in mine[:6]:
            ic = r.get('m_SkillIcon')
            if ic and ic not in icons: icons.append(ic)
    print(b, 'skills', len(mine), 'icons', icons[:6])