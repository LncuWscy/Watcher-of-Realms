# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
env = UnityPy.load(DOC + r'\Document.unity3d')
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc, str) else bytes(sc)
t = delim.parse_table(tabs['Skill'], name='Skill')
print('Skill schema:', [f['name'] for f in t['schema']])
rows = {}
for i, e in enumerate(t['dict']):
    rows[(e['key'][0], e['key'][1])] = t['rows'][i]
for k in ((243901,1),(243930,1),(236901,1),(236930,1)):
    r = rows.get(k)
    if not r: print(k, 'MISSING'); continue
    print('===', k)
    for f, v in r.items():
        if v not in (None, '', 0, [], [0]):
            print('   %-30s %r' % (f, v))
