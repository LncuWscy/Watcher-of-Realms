# -*- coding: utf-8 -*-
import sys, struct, os
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'

def load(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        break
    lay = E.parse_layout(b)
    C, per = lay['C'], lay['dbs']//lay['ec']
    kv = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, C+8+per*i)
        idx = struct.unpack_from('<I', b, off)[0]
        kv[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return kv

paths = {
 'NEW154': r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d',
 'NEW154b': r'F:\Yx\222\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d',
 'OURS': r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d',
}
for tag, p in paths.items():
    if not os.path.exists(p):
        print(tag, 'missing', p); continue
    kv = load(p)
    nonempty = sum(1 for v in kv.values() if v)
    print('%-9s keys=%-7d nonempty=%-7d size=%d' % (tag, len(kv), nonempty, os.path.getsize(p)))
