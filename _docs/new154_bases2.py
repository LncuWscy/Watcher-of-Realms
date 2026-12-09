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
    ents=[]
    for i in range(ec):
        k,off = struct.unpack_from('<II', b, C+8+per*i)
        ents.append((k,off))
    out={}
    for k,off in ents:
        out[k] = pool[struct.unpack_from('<I', b, off)[0]]
    return out

new = entries(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
pairs = [(int(a), b, int(c)) for a,b,c in json.load(open(r'D:\Yx\WOR\_docs\new154\pairs.json', encoding='utf-8'))]
bases = collections.Counter(((k - i) & 0xffffffff) for i, n, k in pairs)
print('distinct bases', len(bases))
# verify hypothesis: for base with count>=3, keys base+id exist
good = []
for b, c in bases.items():
    if c < 2: continue
    ok = 0; tot = 0
    for i, n, k in pairs:
        if ((k - i) & 0xffffffff) == b:
            tot += 1
            if new.get((b + i) & 0xffffffff) == n: ok += 1
    if tot and ok == tot:
        good.append((b, c))
print('validated bases', len(good))
# For each validated base, read new hero ids
newids = [2376, 2383, 2390, 2432, 2434, 2435, 2437, 2440, 2446, 2447, 2449, 2461]
for b, c in sorted(good, key=lambda x: -x[1]):
    vals = [new.get((b + i) & 0xffffffff) for i in newids]
    if any(vals):
        print(hex(b), 'count', c, vals)
