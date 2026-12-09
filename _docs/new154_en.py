# -*- coding: utf-8 -*-
import os, sys, struct, zlib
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
    out={}
    for i in range(ec):
        k,off = struct.unpack_from('<II', b, C+8+per*i)
        out[k] = pool[struct.unpack_from('<I', b, off)[0]]
    return out
base = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document'
cn = entries(os.path.join(base,'AllLanguageCN.unity3d'))
en = entries(os.path.join(base,'AllLanguageEN.unity3d'))
print('cn', len(cn), 'en', len(en), 'shared keys', len(set(cn)&set(en)))
k=3843217805
print('key sample cn', cn.get(k), '| en', en.get(k))
for kk in list(cn)[:3]:
    print(kk, cn[kk], '|', en.get(kk))
# test crc of EN text
hits=0
for kk,v in list(en.items())[:5000]:
    if v and (zlib.crc32(v.encode())&0xffffffff)==kk: hits+=1
print('crc32(en text)==key hits in 5000:', hits)
