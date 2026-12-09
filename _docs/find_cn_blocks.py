
# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r"D:\Yx\WOR\_offline_missing")
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E
import UnityPy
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
import re
for tag in ("23801","23802","24221","24222","23771","23772","24391","24392"):
    hits=[i for i,s in enumerate(cn) if s and ("[%s," % tag) in s or (s and ("[%s]" % tag) in s)]
    print(tag, "count", len(hits), hits[:12])
