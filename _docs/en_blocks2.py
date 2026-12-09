
# -*- coding: utf-8 -*-
import sys, struct, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def pool_of(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
        return E.parse_layout(b)['pool']
    return []

en = pool_of(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
print("=== EN 43710..43830 (Amelia / Rokesh / Galloway blocks)")
for i in range(43710, min(len(en), 43840)):
    print("%5d | %s" % (i, (en[i] or '')[:150].replace(chr(10),' ')))
