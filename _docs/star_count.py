# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
p = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'
env = UnityPy.load(p)
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    break
lay = E.parse_layout(b)
pool = lay['pool']
star = [i for i,s in enumerate(pool) if s and set(s) == {'*'}]
print('pool size', len(pool), 'all-star entries', len(star))
from collections import Counter
c = Counter(pool[i] for i in star)
print(c.most_common(10))
# 这些池条目被哪些键引用
C, per = lay['C'], lay['dbs']//lay['ec']
refs = {}
for i in range(lay['ec']):
    k, off = struct.unpack_from('<II', b, C+8+per*i)
    idx = struct.unpack_from('<I', b, off)[0]
    refs.setdefault(idx, []).append(k)
for i in star[:3]:
    print(pool[i], '-> keys', refs.get(i, [])[:5], 'count', len(refs.get(i, [])))
