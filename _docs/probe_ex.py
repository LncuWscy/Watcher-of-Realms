
# -*- coding: utf-8 -*-
import sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def grab(p):
    env = UnityPy.load(p)
    out=[]
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
        out.append((d.m_Name, b))
    return out

for tag,p in (("OURS", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d"),
              ("NEW",  r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")):
    for name,b in grab(p):
        print("===", tag, name, len(b), b[:16])
        txt = b.decode("utf-8","replace")
        print(txt[:1500])
        print("...")
