
# -*- coding: utf-8 -*-
import sys, json, struct
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def grab(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))

for tag,p in (("OURS", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d"),
              ("NEW", r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")):
    b = grab(p); lay = E.parse_layout(b)
    pool = lay["pool"]
    for needle in ("追命苍翼","寒银绝手","白银之歌游骑","暗巷狡龙","蒙面怪客","春之挽歌"):
        hits = [i for i,s in enumerate(pool) if s and needle in s]
        print(tag, needle, "hits", len(hits), [pool[i][:50] for i in hits[:2]])
