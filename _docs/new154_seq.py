# -*- coding: utf-8 -*-
import os, sys, json, struct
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
def seq(path):
    nm,b = grab(path)
    pool,q = delim.read_pool(b,17)
    A,B,C = struct.unpack_from('<III', b, q+1)
    dbs,ec = struct.unpack_from('<II', b, C)
    per = dbs//ec
    ents=[]
    for i in range(ec):
        k,off = struct.unpack_from('<II', b, C+8+per*i)
        ents.append((k,off))
    ents.sort(key=lambda e:e[1])   # file order = insertion order?
    out=[]
    for k,off in ents:
        idx = struct.unpack_from('<I', b, off)[0]
        out.append((k, pool[idx] if idx < len(pool) else None))
    return out

old = seq(r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
new = seq(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
print('old', len(old), 'new', len(new))
print('first 10 old', old[:5])
print('first 10 new', new[:5])
# quick alignment: check if off-order equals key-sorted order
print('old sorted-by-off first keys', [k for k,v in old[:5]])
json.dump({'old':[[k,v] for k,v in old], 'new':[[k,v] for k,v in new]}, open(r'D:\Yx\WOR\_docs\new154\langseq.json','w',encoding='utf-8'), ensure_ascii=False)
