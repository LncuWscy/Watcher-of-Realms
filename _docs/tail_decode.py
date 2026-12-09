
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

def xoridx(bs):
    return bytes((c ^ (i & 0xFF)) & 0xFF for i, c in enumerate(bs))

def tail(p, tag):
    name,b = grab(p); lay = E.parse_layout(b)
    ts = lay['C'] + 8 + lay['dbs']
    if ts+8 > len(b): print(tag,"no tail"); return
    tdbs, tec = struct.unpack_from("<II", b, ts)
    print("=====", tag, "tec", tec, "tdbs", tdbs)
    q = ts+8; end = ts+8+tdbs
    i = 0
    while q < end and i < tec:
        n = b[q]
        q += 1
        key = xoridx(b[q:q+n]); q += n
        val = struct.unpack_from("<I", b, q)[0]; q += 4
        print("   %-46r -> %d" % (key, val))
        i += 1
for tag,p in (("OURS", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d"),
              ("BAK154", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d.bak154"),
              ("NEW154", r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")):
    tail(p, tag)
