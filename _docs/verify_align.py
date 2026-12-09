
# -*- coding: utf-8 -*-
import sys, struct, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E, delim, UnityPy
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
    refs = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            refs.setdefault(idx, []).append(k)
    return lay['pool'], refs
cnp, cnr = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
# 2264 是"正常英雄"：找它的技能名/描述块。先看 2264 的 Skill 行
t = delim.parse_table(open(r"D:\Yx\WOR\_docs\muf\Skill.bytes","rb").read(), name="Skill")
d, rows = t["dict"], t["rows"]
by = {}
for i,e in enumerate(d): by.setdefault(e["key"][0], []).append(i)
ids = sorted(i for i in by if i//1000 == 2264 or (226400 <= i < 226500))
print("2264-ish skill ids:", ids[:20])
# 找 2264 的文本块：用 m_script 内容? 先按 "2264" 出现在池里搜索
hits = [(i,s) for i,s in enumerate(cnp) if s and "2264" in s]
print("pool containing 2264:", hits[:10])
# 换法：Unit 2264 名字"怒心"在池里的位置
nm = [(i,s) for i,s in enumerate(cnp) if s == "怒心"]
print("怒心 idx", nm)
if nm:
    a = nm[0][0]
    for i in range(a-4, a+40):
        print("%5d | %s" % (i, (cnp[i] or '')[:80].replace(chr(10),' ')))
