# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'

def load(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        break
    lay = E.parse_layout(b)
    C, dbs, ec = lay['C'], lay['dbs'], lay['ec']
    per = dbs // ec
    ids = {}
    for i in range(ec):
        k, off = struct.unpack_from('<II', b, C+8+per*i)
        idx = struct.unpack_from('<I', b, off)[0]
        ids[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    ts = C + 8 + dbs
    tdbs, tec = struct.unpack_from('<II', b, ts)
    q = ts + 8
    tail = []
    for _ in range(tec):
        n = b[q]; q += 1
        raw = b[q:q+n]; q += n
        key = bytes((c ^ (i & 0xFF)) & 0xFF for i, c in enumerate(raw)).decode('utf-8','replace')
        val = struct.unpack_from('<I', b, q)[0]; q += 4
        tail.append((key, val))
    return lay, ids, tail, ts, tdbs, tec

lay, ids, tail, ts, tdbs, tec = load(DOC + r'\ExLanguageCN_0.unity3d.bak154ex')
print('Ex ids', len(ids), 'tail', len(tail))
for k, v in tail:
    print('  %-40s -> %-12d inExDict=%s' % (k, v, v in ids))
