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
pairs = {(int(a)): int(c) for a,b,c in json.load(open(r'D:\Yx\WOR\_docs\new154\pairs.json', encoding='utf-8'))}
# position of each key in file order
pos = {k:i for i,(k,v) in enumerate(old)}
rows = sorted(((pos[k], uid) for uid,k in pairs.items() if k in pos))
print('pairs with pos', len(rows))
print('first 20 (pos, unitid):')
for p in rows[:20]: print('  ', p)
print('last 10:')
for p in rows[-10:]: print('  ', p)
# check monotonic runs
mono = sum(1 for i in range(1,len(rows)) if rows[i][1] > rows[i-1][1])
print('ascending fraction', mono, '/', len(rows)-1)
