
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

for tag,p in (("OURS", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d"),
              ("NEW",  r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")):
    name, b = grab(p)
    print("=====", tag, name, len(b))
    lay = E.parse_layout(b)
    print("  pool", len(lay['pool']), "flags2", lay['flags2'], "A", lay['A'], "B", lay['B'], "C", lay['C'], "dbs", lay['dbs'], "ec", lay['ec'])
    for i,s in enumerate(lay['pool'][:40]):
        print("   pool[%d] %r" % (i, s[:90]))
