
# -*- coding: utf-8 -*-
import sys, struct, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def lang(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
        break
    lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    refs = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            refs.setdefault(idx, []).append(k)
    return lay['pool'], refs

cnp, cnr = lang(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
enp, enr = lang(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")

# 键 -> CN 文本
def keymap(pool, refs):
    m = {}
    for idx, ks in refs.items():
        for k in ks:
            m.setdefault(k, pool[idx])
    return m
cn_of_key = keymap(cnp, cnr)

out = {}
for tag, lo, hi in (("2439", 43660, 43715), ("2377", 43736, 43756), ("2380", 43715, 43736), ("2422", 43775, 43802)):
    rows = []
    for i in range(lo, hi):
        ks = enr.get(i, [])
        cn = ''
        for k in ks:
            if k in cn_of_key and cn_of_key[k]:
                cn = cn_of_key[k]; break
        rows.append({"idx": i, "en": enp[i], "cn": cn, "keys": ks})
    out[tag] = rows
json.dump(out, open(r"D:\Yx\WOR\_docs\hero_blocks.json","w",encoding="utf-8"), ensure_ascii=False, indent=1)
for tag, rows in out.items():
    print("=====", tag, len(rows))
    for r in rows:
        print("%d | %-70s | %s" % (r["idx"], (r["en"] or '')[:68].replace(chr(10),' '), (r["cn"] or '')[:70].replace(chr(10),' ')))
