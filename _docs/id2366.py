# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
env = UnityPy.load(os.path.join(SA, 'Document', 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)

def rows(nm):
    if nm not in tabs: return [], {}
    t = delim.parse_table(tabs[nm], name=nm, decode=True)
    return t['rows'], {t['dict'][i]['key'][0]: r for i, r in enumerate(t['rows'])}

for tbl in ('HeroStory','HeroInfo','HeroRelationship','HeroTag','HeroGrowing'):
    rs, idx = rows(tbl)
    if not rs: print(tbl, 'no rows'); continue
    r = idx.get(2366)
    print('===', tbl, 'rows', len(rs), '| 2366:', {k: v for k, v in (r or {}).items() if v not in (None, '', [], 0)})