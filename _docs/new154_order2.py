# -*- coding: utf-8 -*-
import json, io, os, sys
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
def entries(path):
    nm,b = grab(path)
    pool,q = delim.read_pool(b,17)
    A,B,C = struct.unpack_from('<III', b, q+1)
    dbs,ec = struct.unpack_from('<II', b, C)
    per = dbs//ec
    ents=[]
    for i in range(ec):
        k,off = struct.unpack_from('<II', b, C+8+per*i)
        ents.append((off,k))
    ents.sort()
    return [(k, pool[struct.unpack_from('<I', b, off)[0]]) for off,k in ents]

old = entries(r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
pos = {k:i for i,(k,v) in enumerate(old)}
val = {i:(k,v) for i,(k,v) in enumerate(old)}
pairs = [(int(a), b, int(c)) for a,b,c in json.load(open(r'D:\Yx\WOR\_docs\new154\pairs.json', encoding='utf-8'))]
pairs = [p for p in pairs if p[2] in pos]
pairs.sort()
print('anchors', len(pairs))
viol = [(pairs[i][0], pairs[i][2]-pairs[i-1][2]) for i in range(1,len(pairs)) if pairs[i][2] < pairs[i-1][2]]
print('position violations', len(viol), viol[:10])
print('first 5', [(u, pos[k], n) for u,n,k in pairs[:5]])
print('gaps sample', [(pairs[i][0], pos[pairs[i][2]]-pos[pairs[i-1][2]]) for i in range(1,12)])
