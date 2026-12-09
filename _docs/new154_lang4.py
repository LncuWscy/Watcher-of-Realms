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

for tag,p in (('NEW', r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'),):
    nm, b = grab(p)
    print(tag, nm, len(b), b[:12])
    print('ver', b[12], 'poolCount', struct.unpack_from('<I',b,13)[0])
    pool, q = delim.read_pool(b, 17)
    print('pool read', len(pool), 'q', q)
    print('sample', pool[:5])
    print('flags2', b[q], 'A,B,C', struct.unpack_from('<III', b, q+1))
    print('tail bytes', b[q+13:q+13+32].hex())
    A,B,C = struct.unpack_from('<III', b, q+1)
    print('C', C, 'len', len(b), 'dbs/ec', struct.unpack_from('<II', b, C))
