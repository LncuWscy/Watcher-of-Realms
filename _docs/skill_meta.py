
# -*- coding: utf-8 -*-
import sys, struct, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E
import delim, UnityPy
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
    kv = {}
    refs = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            kv[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
            refs.setdefault(idx, []).append(k)
    return lay['pool'], refs, kv

cnp, cnr, cnkv = lang(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
enp, enr, enkv = lang(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")

# Skill 表
t = delim.parse_table(open(r"D:\Yx\WOR\_docs\muf\Skill.bytes","rb").read(), name="Skill")
d, rows = t["dict"], t["rows"]
by = {}
for i,e in enumerate(d): by.setdefault(e["key"][0], []).append(i)

def info(sid):
    i = by[sid][0]; r = rows[i]
    return dict(type=r.get("m_Type"), cls=r.get("m_Classify"), cd=r.get("m_CD"),
                icon=r.get("m_SkillIcon"), script=r.get("m_script"),
                formula=r.get("m_SkillSimpleFormula"), tag=r.get("m_SkillTag"))

heroes = {
 2439: [243901,243903,243905,243907,243908,243930,243940,243950,243960,243970,243980,243999],
 2377: [237701,237703,237705,237707,237730,237750,237770,237799],
 2380: [238001,238003,238007,238008,238030,238033,238034,238050,238065,238066,238075,238099],
 2422: [242201,242203,242205,242212,242230,242250,242260,242265,242299],
}
for hid, ids in heroes.items():
    print("=====", hid)
    for sid in ids:
        if sid not in by: print("  ", sid, "MISSING"); continue
        inf = info(sid)
        print("  %-7d type=%-3s cls=%-5s cd=%-5s icon=%-12s formula=%s" % (
            sid, inf["type"], inf["cls"], inf["cd"], inf["icon"], json.dumps(inf["formula"], ensure_ascii=False)[:90]))
