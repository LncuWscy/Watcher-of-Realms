# -*- coding: utf-8 -*-
import os, sys, json, struct, zlib
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def grab(bundle):
    env = UnityPy.load(bundle)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d=o.read(); sc=getattr(d,'m_Script',None)
        return str(getattr(d,'m_Name','') or ''), (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    return None,None
def load(path):
    nm,b = grab(path)
    pool,q = delim.read_pool(b,17)
    A,B,C = struct.unpack_from('<III', b, q+1)
    dbs,ec = struct.unpack_from('<II', b, C)
    per = dbs//ec
    ents=[]
    for i in range(ec):
        k,off = struct.unpack_from('<II', b, C+8+per*i)
        ents.append((k,off))
    ents.sort(key=lambda e:e[1])
    rows={}
    for i,(k,off) in enumerate(ents):
        end = ents[i+1][1] if i+1<len(ents) else C
        idx = struct.unpack_from('<I', b, off)[0]
        rows[k] = pool[idx] if idx < len(pool) else None
    return rows
new = load(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
for v in ('取消','确定','提示'):
    ks=[k for k,val in new.items() if val==v]
    print(v, len(ks), [hex(k) for k in ks[:6]])
