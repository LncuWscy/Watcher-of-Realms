
# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def pool(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
        return E.parse_layout(b)['pool']
    return []
cn = pool(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
for i in range(44455, 44620):
    print("%5d | %s" % (i, (cn[i] or '')[:70].replace(chr(10),' ')))
