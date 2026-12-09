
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

cn = pool_of(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
en = pool_of(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
for needle in ("投掷","赏金","附近有敌人","短刃","冷酷","老练","猎手直觉","Garroq","Bounty","Cold Calc","Veteran"):
    a = [s for s in cn if s and needle in s][:3]
    b = [s for s in en if s and needle in s][:3]
    print("%-10s CN=%d %s | EN=%d %s" % (needle, len([s for s in cn if s and needle in s]), a, len([s for s in en if s and needle in s]), b))
