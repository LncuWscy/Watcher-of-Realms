# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
env = UnityPy.load(DOC + r'\AllLanguageCN.unity3d')
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    break
lay = E.parse_layout(b)
pool = lay['pool']
for lo, hi, tag in ((44450,44520,'2439'), (44500,44540,'2380'), (44525,44560,'2377'), (44560,44605,'2422')):
    print('#####', tag, lo, hi)
    for i in range(lo, hi):
        print('%5d | %s' % (i, (pool[i] or '')[:70].replace('\n',' ')))
