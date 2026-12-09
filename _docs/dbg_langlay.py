# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def grab(bundle):
    env = UnityPy.load(bundle)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    return None

for tag, p in (('OLD', r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'),
               ('NEW', r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')):
    b = grab(p)
    pool, q = E._read_pool(b)
    flags2 = b[q]
    A, B, C = struct.unpack_from('<III', b, q+1)
    print(tag, 'len', len(b), 'pool', len(pool), 'q', q, 'flags2', flags2, 'A', A, 'B', B, 'C', C)
    ok = (C+8 <= len(b))
    if ok:
        dbs, ec = struct.unpack_from('<II', b, C)
        print('   C ok: dbs', dbs, 'ec', ec, 'C+8+dbs', C+8+dbs, 'len', len(b), 'match', C+8+dbs==len(b))
    cand = struct.unpack_from('<I', b, q+13)[0]
    print('   q+13 u32 =', cand, '-> +8+dbs?')
    if cand + 8 <= len(b):
        d2, e2 = struct.unpack_from('<II', b, cand)
        print('      dbs', d2, 'ec', e2, 'end', cand+8+d2, 'match', cand+8+d2==len(b))
