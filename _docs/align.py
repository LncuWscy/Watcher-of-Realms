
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
    return lay, out
layc, cn = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
laye, en = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
# 找 44457..44510 (CN) 与 43662..43715 (EN) 的键交集，配对
def keys_of(pool, idxs):
    # 反查：池索引 -> 键
    return None
# 直接：对 CN 块每个池索引，找它的键（用 refs）
def refs(p):
    name,b = grab(p); lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    r = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            r.setdefault(idx, []).append(k)
    return lay['pool'], r
cnp, cnr = refs(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
enp, enr = refs(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
# EN 块 43662..43714
en_block = {i: enr.get(i, []) for i in range(43662, 43715)}
# 建立 key -> cn text
key2cn = {}
for i, ks in en_block.items():
    for k in ks:
        v = cn.get(k)
        if v: key2cn[k] = v
print("%-5s %-46s | %-44s" % ("ENidx", "EN", "CN(same key)"))
for i in range(43662, 43715):
    e = enp[i] or ''
    ks = enr.get(i, [])
    c = ''
    for k in ks:
        if k in key2cn: c = key2cn[k]; break
    print("%-5d %-46s | %-44s" % (i, e[:44].replace(chr(10),' '), c[:42].replace(chr(10),' ')))
