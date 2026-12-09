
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
def kv(p):
    name,b = grab(p); lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    ents=[]
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        ents.append((off,k))
    ents.sort()
    out={}
    for j,(off,k) in enumerate(ents):
        end = ents[j+1][0] if j+1<len(ents) else C
        if end-off!=4: continue
        idx = struct.unpack_from("<I", b, off)[0]
        out[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return out
cn = kv(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
ex = kv(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")
print("cn", len(cn), "ex", len(ex))
print("ex subset of cn:", len(set(ex)-set(cn)), "missing")
diff = [(k, ex[k], cn.get(k)) for k in ex if k in cn and ex[k]!=cn[k]]
print("value mismatch:", len(diff))
for k,a,b in diff[:5]: print("  ", k, repr(a)[:50], "|", repr(b)[:50])
# now: keys referencing garroq block (44457..44535) — are they in ex?
refs = {}
for k,v in cn.items():
    pass
print()
print("ex sample keys:", sorted(ex)[:5])
