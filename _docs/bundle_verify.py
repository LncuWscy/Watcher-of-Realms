# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OUT = r'D:\Yx\WOR\_docs\bundle_test\Document.unity3d'
env = UnityPy.load(OUT)
print('objects', sum(1 for _ in env.objects))
n = 0
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    nm = str(getattr(d,'m_Name',''))
    sc = d.m_Script
    raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    if nm == 'Unit':
        print('Unit len in repacked', len(raw), 'expect 1537268')
        sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
        import delim
        t = delim.parse_table(raw, name='Unit', decode=True)
        print('Unit decoded rows', len(t['rows']), 'reason', t['reason'][:60])
    if nm == 'Item':
        print('Item len in repacked', len(raw))
    n += 1
print('textassets', n)
