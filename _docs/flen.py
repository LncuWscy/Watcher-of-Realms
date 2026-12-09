
# -*- coding: utf-8 -*-
import sys, struct, json, re
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E, delim, UnityPy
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

enp, enr = lang(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
cnp, cnr = lang(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
cn_of = {}
for idx, ks in cnr.items():
    for k in ks: cn_of.setdefault(k, cnp[idx])

t = delim.parse_table(open(r"D:\Yx\WOR\_docs\muf\Skill.bytes","rb").read(), name="Skill")
d, rows = t["dict"], t["rows"]
sby = {}
for i,e in enumerate(d): sby.setdefault(e["key"][0], []).append(i)

def formula_len(sid):
    i = sby[sid][0]
    f = rows[i].get("m_SkillSimpleFormula") or []
    return len(f)

def max_skm(text):
    if not text: return 0
    nums = [int(x) for x in re.findall(r'\{skm(\d+)\}', text)]
    return max(nums) if nums else 0

HERO_SKILLS = {
 2439: [243901,243903,243905,243907,243908,243999],
 2377: [237701,237703,237705,237707,237799],
 2380: [238001,238003,238007,238008,238099],
 2422: [242201,242203,242205,242299],
}
for hid, ids in HERO_SKILLS.items():
    print("=====", hid)
    for sid in ids:
        print("   ", sid, "formula_len", formula_len(sid), "icon", rows[sby[sid][0]].get("m_SkillIcon"), "type", rows[sby[sid][0]].get("m_Type"))
