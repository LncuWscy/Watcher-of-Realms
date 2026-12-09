# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
BASE = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
p = os.path.join(BASE, 'ExLanguageCN_0.unity3d')
env = UnityPy.load(p)
b = None
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    break
lay = E.parse_layout(b)
print('flags2', lay['flags2'], 'ec', lay['ec'], 'dbs', lay['dbs'], 'A', lay['A'], 'B', lay['B'])
print('pool', len(lay['pool']))
per = lay['dbs'] // lay['ec'] if lay['ec'] else 0
print('per', per)
if per == 8:
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, lay['C'] + 8 + per*i)
        ents.append((k, off))
    ents.sort(key=lambda e: e[1])
    for j, (k, off) in enumerate(ents[:15]):
        end = ents[j+1][1] if j+1 < len(ents) else lay['C']
        idx = struct.unpack_from('<I', b, off)[0]
        print(' key', k, hex(k), '->', repr(lay['pool'][idx]) if idx < len(lay['pool']) else None)
    # 找 2366 / 2347 相关
    for k, off in ents:
        pass