# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def grab(bundle):
    env = UnityPy.load(bundle)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read()
        sc = d.m_Script
        return str(getattr(d,'m_Name','') or ''), (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    return None, None

def read_all(path):
    nm, b = grab(path)
    lay = E.parse_layout(b)
    per = lay['dbs'] // lay['ec']
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, lay['C'] + 8 + per*i)
        ents.append((off, k))
    ents.sort()
    rows = {}
    for j, (off, k) in enumerate(ents):
        end = ents[j+1][0] if j+1 < len(ents) else lay['C']
        if end - off != 4: 
            rows[k] = None; continue
        idx = struct.unpack_from('<I', b, off)[0]
        rows[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return rows, b, lay

o_rows, ob, olay = read_all(r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
n_rows, nb, nlay = read_all(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
print('old', len(o_rows), 'new', len(n_rows))
print('old-only', len({k for k in o_rows if k not in n_rows}))
print('changed', sum(1 for k in o_rows if k in n_rows and o_rows[k] != n_rows[k]))
