
# -*- coding: utf-8 -*-
import sys, struct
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
def pool_of(p):
    name,b = grab(p); lay = E.parse_layout(b)
    return lay['pool']
for tag,p in (("CN", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d"),
              ("EN", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d"),
              ("JP", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageJapan.unity3d")):
    pool = pool_of(p)
    print("=====", tag, len(pool))
    for i in range(44440, 44475):
        if i < len(pool): print("  %5d | %s" % (i, (pool[i] or '')[:80].replace(chr(10),' ')))
