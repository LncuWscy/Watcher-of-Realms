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
C, per = lay['C'], lay['dbs']//lay['ec']
kv = {}
for i in range(lay['ec']):
    k, off = struct.unpack_from('<II', b, C+8+per*i)
    idx = struct.unpack_from('<I', b, off)[0]
    kv[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
for v in ('一刃双雕',):
    hits = [(k, val) for k, val in kv.items() if val == v]
    print(v, hits)
# 打印该值全文
for k, val in hits[:3]:
    print(k, repr(val)[:200])
