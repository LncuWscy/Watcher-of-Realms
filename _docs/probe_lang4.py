
# -*- coding: utf-8 -*-
import sys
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
              ("NEW",  r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")):
    b = grab(p); lay = E.parse_layout(b); pool = lay["pool"]
    for needle in ("风息","风息状态","进入风息","每10秒"):
        hits=[s for s in pool if s and needle in s]
        print(tag, needle, len(hits), [h[:70] for h in hits[:3]])
