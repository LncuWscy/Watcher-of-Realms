# -*- coding: utf-8 -*-
import json, os, sys, struct, collections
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
    ents=[struct.unpack_from('<II', b, C+8+per*i) for i in range(ec)]
    return {k: pool[struct.unpack_from('<I', b, off)[0]] for k,off in ents}

new = entries(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
pairs = [(int(a), b, int(c)) for a,b,c in json.load(open(r'D:\Yx\WOR\_docs\new154\pairs.json', encoding='utf-8'))]
bases = collections.Counter(((k - i) & 0xffffffff) for i, n, k in pairs)
good=[]
for b,c in bases.items():
    tot=sum(1 for i,n,k in pairs if ((k-i)&0xffffffff)==b)
    if tot>=2 and all(new.get((b+i)&0xffffffff)==n for i,n,k in pairs if ((k-i)&0xffffffff)==b):
        good.append((b,tot))
print('validated', len(good))
newids=[2376,2383,2390,2432,2434,2435,2437,2440,2446,2447,2449,2461,8066,26501]
for b,tot in good:
    vals=[new.get((b+i)&0xffffffff) for i in newids]
    print(hex(b), tot, vals)
