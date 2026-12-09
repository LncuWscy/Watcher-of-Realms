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
for nm in ('LoadingGroup','LoadingSet','SpecialLoading'):
    if nm not in tabs: print(nm, 'MISSING'); continue
    t = delim.parse_table(tabs[nm], name=nm, decode=True)
    print('===', nm, 'rows', len(t['rows'] or []), 'reason', t['reason'][:40])
    print('   hdr', [f['name'] for f in (t['schema'] or [])][:10])
    print('   pool', t['pool'][:10])