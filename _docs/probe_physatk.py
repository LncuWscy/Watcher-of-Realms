
# -*- coding: utf-8 -*-
import sys, struct, zlib, hashlib
sys.path.insert(0, r"D:\Yx\WOR\_docs")
sys.path.insert(0, r"D:\Yx\WOR\_WOR_Offline".replace("_WOR","") + "WOR_Offline\\server")
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def load(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
        break
    lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    refs = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            refs.setdefault(idx, []).append(k)
    return lay['pool'], refs
cnp, cnr = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
for target in ("物理攻击","魔法攻击"):
    idxs = [i for i,s in enumerate(cnp) if s == target]
    print(target, "pool idx", idxs, "keys", [cnr.get(i) for i in idxs])
