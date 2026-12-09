# -*- coding: utf-8 -*-
import json, io, os, sys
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
print('bundle Unit rows', len(t['rows']), 'reason', t['reason'][:30])
keys = [t['dict'][i]['key'][0] for i in range(len(t['rows']))]
u = {k: r for k, r in zip(keys, t['rows'])}
for b in (2336, 2346, 2366, 2371, 2376, 2383, 2390, 2434, 2435, 2437):
    r = u.get(b)
    print(' ', b, 'type', r.get('m_Type') if r else 'MISSING', 'q', r.get('m_Quality') if r else '-')
print()
cfg = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
cu = cfg['tables']['Unit']
h = cu['hdr']; it = h.index('m_Type'); ik = h.index('m_ID')
m = {r[ik]: r[it] for r in cu['rows']}
print('cfg469 Unit rows', len(cu['rows']))
for b in (2336, 2346, 2366, 2371, 2376, 2383, 2390, 2434, 2435, 2437):
    print(' ', b, 'type', m.get(b))