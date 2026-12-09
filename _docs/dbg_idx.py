# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
env = UnityPy.load(os.path.join(SA, 'Document', 'Document.unity3d'))
raw = None
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    if str(getattr(d,'m_Name','')) != 'Unit': continue
    sc = d.m_Script
    raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    break
t = delim.parse_table(raw, name='Unit', decode=True)
print('rows', len(t['rows']), 'dict', len(t['dict']))
print('dict[4426]', t['dict'][4426])
print('rows[4426] keys', list(t['rows'][4426].items())[:4], '...', list(t['rows'][4426].items())[-2:])
print('dict[0]', t['dict'][0], 'rows[0] m_ID', t['rows'][0].get('m_ID'))
print('dict_key_types', t['dict_key_types'])
print('schema len', len(t['schema']))