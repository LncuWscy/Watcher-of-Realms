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

old = load(r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
new = load(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
print('old lang rows', len(old), 'new', len(new))
print('old has 3843217805?', old.get(3843217805))
print('new-only keys', len(set(new)-set(old)), 'old-only', len(set(old)-set(new)))

# build value -> keys
val2key = {}
for k,v in old.items():
    val2key.setdefault(v, []).append(k)

cfg = json.load(open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
unit = cfg['tables']['Unit']
hdr = unit['hdr']; rows = unit['rows']
iN = hdr.index('m_mName'); iID = hdr.index('m_ID')
pairs = []
for r in rows:
    nmv = r[iN]
    if not nmv or not isinstance(nmv,str) or set(nmv.strip())=={'*'}: continue
    ks = val2key.get(nmv)
    if ks and len(ks)==1:
        pairs.append((r[iID], nmv, ks[0]))
print('resolvable pairs', len(pairs), 'of', len(rows))
for p in pairs[:15]: print(p)
json.dump(pairs, open(r'D:\Yx\WOR\_docs\new154\pairs.json','w',encoding='utf-8'), ensure_ascii=False)
