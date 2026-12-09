
# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
env = UnityPy.load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    raw = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    break
lay = E.parse_layout(raw)
C,per = lay['C'], lay['dbs']//lay['ec']
ents=[(struct.unpack_from("<I", raw, C+8+per*i)[0], struct.unpack_from("<I", raw, C+8+per*i+4)[0]) for i in range(lay['ec'])]
sortedc = sorted(ents, key=lambda e: e[1])
pool = lay['pool']
for i in range(294750, 294790):
    k, off = sortedc[i]
    idx = struct.unpack_from("<I", raw, off)[0]
    print("%6d key=%-11d idx=%-6d %r" % (i, k, idx, (pool[idx] if idx < len(pool) else None)))
