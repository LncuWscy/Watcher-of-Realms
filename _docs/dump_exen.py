
# -*- coding: utf-8 -*-
import sys, struct, os
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def grab(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return d.m_Name, (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
def dump(p, tag, maxn=200):
    name,b = grab(p); lay = E.parse_layout(b)
    print("=====", tag, name, "pool", len(lay['pool']), "ec", lay['ec'])
    for i,s in enumerate(lay['pool'][:maxn]):
        print("  %3d | %s" % (i, s.replace(chr(10),' ')[:160]))
for tag,p in (("EX-EN", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageEN_0.unity3d"),):
    dump(p, tag, 60)
