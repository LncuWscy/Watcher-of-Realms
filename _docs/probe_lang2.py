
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
        return (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))

def vals(p):
    b = grab(p); lay = E.parse_layout(b)
    C, per = lay['C'], lay['dbs']//lay['ec']
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, C+8+per*i)
        ents.append((off,k))
    ents.sort()
    out = {}
    for j,(off,k) in enumerate(ents):
        end = ents[j+1][0] if j+1 < len(ents) else C
        if end-off != 4: continue
        idx = struct.unpack_from('<I', b, off)[0]
        out[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return out

inst = vals(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
new  = vals(r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
old  = vals(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d.bak154")
print("inst", len(inst), "new", len(new), "old", len(old))
diff_new = [k for k in new if inst.get(k) != new[k]]
print("inst vs new differ:", len(diff_new))
for k in diff_new[:5]: print("  ", k, repr(inst.get(k))[:60], "|", repr(new[k])[:60])
only_old = [k for k in old if k not in new]
print("only old:", len(only_old), "missing in inst:", len([k for k in only_old if k not in inst]))
bad = [k for k in only_old if k in inst and inst[k] != old[k]]
print("old-only value mismatch:", len(bad))
for k in bad[:5]: print("  ", k, repr(inst[k])[:60], "|", repr(old[k])[:60])
# mojibake scan on installed values
import re
susp = 0; ex=[]
for k,v in inst.items():
    if not v: continue
    if '\ufffd' in v or '锟' in v or '烫' in v:
        susp += 1
        if len(ex)<5: ex.append((k,v[:60]))
print("suspicious values:", susp, ex)
