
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

def ex_pairs(p):
    name,b = grab(p)
    lay = E.parse_layout(b)
    C,dbs,ec = lay['C'],lay['dbs'],lay['ec']
    per = dbs//ec
    out = {}
    for i in range(ec):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            out[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return out

ours = ex_pairs(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")
new  = ex_pairs(r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")
print("ours", len(ours), "new", len(new))
print("common", len(set(ours)&set(new)), "ours-only", len(set(ours)-set(new)), "new-only", len(set(new)-set(ours)))
# compare values on common keys
bad = [(k, ours[k], new[k]) for k in set(ours)&set(new) if ours[k] != new[k]]
print("value mismatch on common:", len(bad))
for k,a,c in bad[:6]:
    print("  key",k,"\n    ours:",repr(a)[:90],"\n    new :",repr(c)[:90])
# where does 踏风贯林 live
for tag,dd in (("ours",ours),("new",new)):
    for k,v in dd.items():
        if v and "踏风贯林" in v: print(tag, "key for 踏风贯林:", k)
    for k,v in dd.items():
        if v and "进入" in v and "323690" in v: print(tag, "talent desc key:", k, repr(v)[:60])
