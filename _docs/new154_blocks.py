# -*- coding: utf-8 -*-
import json, os, sys, struct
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

seq = entries(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
pos = {k:i for i,(k,v) in enumerate(seq)}
pairs = [(int(a), b, int(c)) for a,b,c in json.load(open(r'D:\Yx\WOR\_docs\new154\pairs.json', encoding='utf-8'))]
pairs = [p for p in pairs if p[2] in pos]
byid = {}
for uid, nmv, k in pairs: byid.setdefault(uid, []).append((pos[k], nmv, k))
print('units with anchors', len(byid))
# find blocks: sorted anchors by position where id increments by 1 and pos increments by 1
anch = sorted((pos[k], uid) for uid,k in [(u,k) for u,n,k in pairs])
runs = []
cur = [anch[0]]
for a in anch[1:]:
    if a[1] == cur[-1][1] + 1 and a[0] == cur[-1][0] + 1:
        cur.append(a)
    else:
        runs.append(cur); cur=[a]
runs.append(cur)
big = [r for r in runs if len(r) >= 4]
print('runs', len(runs), 'big runs', len(big), [(len(r), r[0][1], r[-1][1]) for r in sorted(big,key=len,reverse=True)[:12]])
# pick the block containing 2371..2390 hero ids if any
for r in runs:
    ids=[x[1] for x in r]
    if 2370 in ids or 2380 in ids or 2390 in ids:
        print('candidate run', r[:5], '...', r[-3:], 'len', len(r))
