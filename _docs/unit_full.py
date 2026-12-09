# -*- coding: utf-8 -*-
import sys, os, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
env = UnityPy.load(os.path.join(DOC, 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc, str) else bytes(sc)

t = delim.parse_table(tabs['Unit'], name='Unit')
fields = [f['name'] for f in t['schema']]
by = {}
for i, e in enumerate(t['dict']): by.setdefault(e['key'][0], []).append(i)
rows = {}
for hid in (2369, 2439, 2380, 2377, 2422):
    r = t['rows'][by[hid][0]]
    rows[hid] = r
    print('=== Unit', hid)
    for f in fields:
        v = r.get(f)
        if v not in (None, '', 0, [], [0], '0'):
            print('   %-28s %r' % (f, v))
