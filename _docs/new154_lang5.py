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

def load_lang(path):
    nm, b = grab(path)
    pool, q = delim.read_pool(b, 17)
    A,B,C = struct.unpack_from('<III', b, q+1)
    dbs, ec = struct.unpack_from('<II', b, C)
    per = dbs//ec
    ents=[]
    for i in range(ec):
        k, off = struct.unpack_from('<II', b, C+8+per*i)
        ents.append((k, off))
    ents.sort(key=lambda e:e[1])
    rows={}
    for i,(k,off) in enumerate(ents):
        end = ents[i+1][1] if i+1<len(ents) else C
        if end-off == 4:
            idx = struct.unpack_from('<I', b, off)[0]
            rows[k] = pool[idx] if idx < len(pool) else None
        else:
            rows[k] = ('LEN%d'%(end-off))
    return nm, pool, rows, dict(A=A,B=B,C=C,dbs=dbs,ec=ec,per=per,pool=len(pool))

nm, pool, rows, meta = load_lang(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
print(nm, meta, 'rows', len(rows))
ks=list(rows)[:5]
for k in ks: print(k, repr(rows[k])[:120])
import collections
pref = collections.Counter()
for k in rows:
    s = rows[k]
print('sample keys', [ (k, rows[k]) for k in list(rows)[:5]])
