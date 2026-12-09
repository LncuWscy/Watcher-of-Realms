# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def from_bytes(p, fj):
    delim.FIELDS_JSON = fj
    t = delim.parse_table(open(p,'rb').read(), name='Unit', decode=True)
    return {t['dict'][i]['key'][0]: r for i, r in enumerate(t['rows'])}
a = from_bytes(r'D:\Yx\WOR\_docs\backport154\Unit.bytes', r'D:\Yx\WOR\_docs\cdat_fields.json')
print('backport154 2346 type', a.get(2346,{}).get('m_Type'), '2336', a.get(2336,{}).get('m_Type'))
env = UnityPy.load(r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\Document.unity3d')
raw = None
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    if str(getattr(d,'m_Name','')) != 'Unit': continue
    sc = d.m_Script
    raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    break
delim.FIELDS_JSON = r'D:\Yx\WOR\_docs\cdat_fields.json'
t = delim.parse_table(raw, name='Unit', decode=True)
b = {t['dict'][i]['key'][0]: r for i, r in enumerate(t['rows'])}
print('installed bundle 2346 type', b.get(2346,{}).get('m_Type'), '2336', b.get(2336,{}).get('m_Type'))
print('len backport', os.path.getsize(r'D:\Yx\WOR\_docs\backport154\Unit.bytes'), 'len bundle', len(raw))