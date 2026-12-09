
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
def load(p):
    name,b = grab(p); lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    refs = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            refs.setdefault(idx, []).append(k)
    return lay, refs

layc, refc = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
laye, refe = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
poolc, poole = layc['pool'], laye['pool']
print("CN idx 44457..44540 referenced?  (value | #keys | keys)")
for i in range(44457, 44541):
    ks = refc.get(i, [])
    print("%5d | %-28s | %d | %s" % (i, (poolc[i] or '')[:26].replace(chr(10),' '), len(ks), ks[:3]))
print()
print("EN Garroq block refs:")
for i in range(43662, 43695):
    ks = refe.get(i, [])
    print("%5d | %-34s | %d | %s" % (i, (poole[i] or '')[:32].replace(chr(10),' '), len(ks), ks[:3]))
