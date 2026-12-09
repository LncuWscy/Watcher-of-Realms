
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
def exmap(p):
    name,b = grab(p); lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    out={}
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            out[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return out
ex = exmap(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")
namekeys = {3538877572:"Garroq/迦洛克", 3298770685:"Rokesh/洛克什", 213656965:"Amelia", 564458090:"Galloway/蒙面怪客",
            973172074:"Garroq2", 191641827:"Rokesh2", 594926367:"Amelia2",
            2064454385:"寒银绝手", 2118156778:"追命苍翼"}
for k,label in namekeys.items():
    print("%-16s %10d -> %s" % (label, k, repr(ex.get(k))[:70] if k in ex else "NOT IN EX"))
print("ex keys", len(ex))
