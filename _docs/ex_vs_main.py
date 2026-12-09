
# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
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
    kv = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            kv[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return kv
ex = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")
main = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
for v in ("瑟芮妮缇","白银之歌游骑","踏风贯林","伊希尔卓菈","春之挽歌","凛冬荆棘"):
    eks = [k for k,x in ex.items() if x == v]
    mks = [k for k,x in main.items() if x == v]
    print("%-8s EX=%s MAIN=%s same=%s" % (v, eks[:3], mks[:3], bool(set(eks)&set(mks))))
