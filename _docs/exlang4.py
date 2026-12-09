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
per = lay['dbs'] // lay['ec']
ents = []
for i in range(lay['ec']):
    k, off = struct.unpack_from('<II', b, lay['C'] + 8 + per*i)
    ents.append((k, off))
ents.sort(key=lambda e: e[1])
for j, (k, off) in enumerate(ents):
    end = ents[j+1][1] if j+1 < len(ents) else lay['C']
    idx = struct.unpack_from('<I', b, off)[0]
    v = lay['pool'][idx] if idx < len(lay['pool']) else None
    if isinstance(v, str) and v and len(v) <= 8 and not v.startswith('攻击') and 'color' not in v:
        print(k, hex(k), repr(v))