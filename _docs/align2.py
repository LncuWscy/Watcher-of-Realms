
# -*- coding: utf-8 -*-
import sys, struct, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def refs(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
        break
    lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    r = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            r.setdefault(idx, []).append(k)
    return lay['pool'], r
enp, enr = refs(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
cnp, cnr = refs(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
# key -> cn value
def kv(pool, r):
    out = {}
    for idx, ks in r.items():
        for k in ks: out.setdefault(k, pool[idx])
    return out
cnkv = kv(cnp, cnr)
def dump(a, b, tag):
    print("=====", tag)
    for i in range(a, b):
        e = enp[i] or ''
        ks = enr.get(i, [])
        c = ''
        for k in ks:
            v = cnkv.get(k)
            if v: c = v; break
        print("%d | %s | %s" % (i, e[:60].replace(chr(10),' '), c[:60].replace(chr(10),' ')))
dump(43736, 43760, "Rokesh 2377")
dump(43775, 43800, "Galloway 2422")
dump(43715, 43736, "Amelia 2380 head")
