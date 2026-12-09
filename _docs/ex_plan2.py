
# -*- coding: utf-8 -*-
import sys, struct, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def raw_of(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return d.m_Name, (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))

def load(p):
    name, b = raw_of(p)
    lay = E.parse_layout(b)
    C, per = lay['C'], lay['dbs']//lay['ec']
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        ents.append((k, off))
    refs = {}
    for k, off in ents:
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            refs.setdefault(idx, []).append(k)
    kv = {k: lay['pool'][struct.unpack_from('<I', b, off)[0]] for k, off in ents if struct.unpack_from('<I', b, off)[0] < len(lay['pool'])}
    return b, lay, ents, refs, kv

mb, mlay, ments, mrefs, mkv = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
eb, elay, eents, erefs, ekv = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")
print("main keys", len(ments), "ex keys", len(eents))
print("ex C", elay['C'], "dbs", elay['dbs'], "ec", elay['ec'], "len", len(eb), "tail", len(eb)-(elay['C']+8+elay['dbs']))

# EN 池块 -> 键
env = UnityPy.load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    enb = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    break
enlay = E.parse_layout(enb)
C2, per2 = enlay['C'], enlay['dbs']//enlay['ec']
enrefs = {}
for i in range(enlay['ec']):
    k, off = struct.unpack_from("<II", enb, C2+8+per2*i)
    if off+4 <= len(enb):
        idx = struct.unpack_from("<I", enb, off)[0]
        enrefs.setdefault(idx, []).append(k)

BLOCKS = {
 2439: [(43662,43714)],
 2380: [(43715,43721), (43774,43774), (43779,43780)],
 2377: [(43736,43753)],
 2422: [(43775,43782), (43783,43798)],
}
want = []
for hid, ranges in BLOCKS.items():
    ks = []
    for lo, hi in ranges:
        for i in range(lo, hi+1):
            ks.extend(enrefs.get(i, []))
    want.append((hid, sorted(set(ks))))
for hid, ks in want:
    have = [k for k in ks if k in mkv and mkv[k]]
    print(hid, "keys", len(ks), "with CN value", len(have))
