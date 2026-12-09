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

nm, b = grab(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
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
    idx = struct.unpack_from('<I', b, off)[0]
    rows[k] = pool[idx] if idx < len(pool) else None

def fnv1a32(s):
    h=0x811c9dc5
    for ch in s.encode('utf-8'):
        h ^= ch; h = (h*0x01000193)&0xffffffff
    return h
def djb2(s):
    h=5381
    for ch in s.encode('utf-8'):
        h=((h*33)+ch)&0xffffffff
    return h
def crc32(s):
    return zlib.crc32(s.encode('utf-8'))&0xffffffff

tests=['Unit_m_mName_2377','Unit_m_mName_2347','Unit_m_mHeroDesignation_2377','m_mName']
for t in tests:
    print(t, 'crc32',crc32(t), rows.get(crc32(t)), '| fnv',fnv1a32(t), rows.get(fnv1a32(t)), '| djb2',djb2(t), rows.get(djb2(t)))

# also count how many values look like names
vals=list(rows.values())
print('sample values', vals[:10])
