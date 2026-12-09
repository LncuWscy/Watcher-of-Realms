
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
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        ents.append((k, off))
    return lay, ents

layc, entc = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
layx, entx = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")
# 主表：键 -> 池索引
def kv(lay, ents):
    out = {}
    for k, off in ents:
        idx = struct.unpack_from("<I", lay['pool'] and bytes() or b"", 0)[0] if False else None
    return out
# 直接：主表 offset->idx
main = {}
for k, off in entc:
    main[k] = off
exkeys = set(k for k, _ in entx)
print("ex keys", len(exkeys))
# 主表按 offset 排序，找 ex 键落在哪些区间
sortedc = sorted(entc, key=lambda e: e[1])
pos = {k: i for i, (k, _) in enumerate(sortedc)}
idxs = sorted(pos[k] for k in exkeys if k in pos)
print("ex keys present in main:", len(idxs), "of", len(exkeys))
print("main positions:", idxs)
# 对应池索引
pools = [struct.unpack_from("<I", open(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d","rb").read(), 0)[0] if False else None]
for i in idxs[:15]:
    k, off = sortedc[i]
    print("  pos", i, "key", k)
