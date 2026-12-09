
# -*- coding: utf-8 -*-
"""构建 ExLanguageCN_0 补丁：把 4 个打码英雄在 AllLanguageCN 里已有的文本键，
   以「追加新键」方式写进 ExLanguageCN_0（只追加，旧行字节不动，避免越界池下标）。"""
import sys, struct, json, shutil, os
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

DOC = r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document"
MAIN = os.path.join(DOC, "AllLanguageCN.unity3d")
EX   = os.path.join(DOC, "ExLanguageCN_0.unity3d")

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
    return b, lay, ents, refs

mb, mlay, ments, mrefs = load(MAIN)
eb, elay, eents, erefs = load(EX)
mpool = mlay['pool']
# 主表键 -> 值
mkv = {}
for k, off in ments:
    idx = struct.unpack_from("<I", mb, off)[0]
    mkv[k] = mpool[idx] if idx < len(mpool) else None

# EN 池块 -> 键
env = UnityPy.load(os.path.join(DOC, "AllLanguageEN.unity3d"))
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
existing = set(k for k,_ in eents)
add = {}
for hid, ranges in BLOCKS.items():
    for lo, hi in ranges:
        for i in range(lo, hi+1):
            for k in enrefs.get(i, []):
                v = mkv.get(k)
                if v and k not in existing:
                    add[k] = v
print("to add:", len(add))
json.dump({str(k): v for k,v in sorted(add.items())}, open(r"D:\Yx\WOR\_docs\ex_add.json","w",encoding="utf-8"), ensure_ascii=False, indent=1)
