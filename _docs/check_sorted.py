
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
def keys(p):
    name,b = grab(p); lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    ks = [struct.unpack_from("<I", b, C+8+per*i)[0] for i in range(lay['ec'])]
    return ks, lay
for tag,p in (("OURS", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d"),
              ("NEW",  r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d"),
              ("BAK",  r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d.bak154")):
    ks, lay = keys(p)
    asc = all(ks[i] < ks[i+1] for i in range(len(ks)-1))
    first_bad = None
    for i in range(len(ks)-1):
        if ks[i] >= ks[i+1]:
            first_bad = i; break
    print(tag, "n", len(ks), "sorted", asc, "first_bad", first_bad, "uniq", len(set(ks)))
