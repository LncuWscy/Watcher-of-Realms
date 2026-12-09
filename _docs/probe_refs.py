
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
    refs = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            refs.setdefault(idx, []).append(k)
    return lay, refs

for tag,p in (("OURS-CN", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d"),
              ("NEW-CN",  r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")):
    lay, refs = load(p)
    pool = lay['pool']
    print("===", tag, "pool", len(pool), "refs", len(refs))
    for idx, label in ((44510,'阿玫莉亚'), (44457,'迦洛克'), (44532,'洛克什'), (45983,'蒙面怪客'), (44511,'寒银绝手'), (44514,'追命苍翼')):
        if idx < len(pool) and pool[idx] == label:
            ks = refs.get(idx, [])
            print("  ", label, "idx", idx, "referenced by", len(ks), "keys:", ks[:4])
        else:
            # find by value
            cand = [i for i,s in enumerate(pool) if s == label]
            print("  ", label, "idx changed ->", cand[:3], "refs", [len(refs.get(c,[])) for c in cand[:3]])
