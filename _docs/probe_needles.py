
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

def pool_of(p):
    name,b = grab(p); lay = E.parse_layout(b)
    return lay['pool']

NEEDLES = ["投掷短刃","冷酷计算","老练之手","猎手直觉","追命苍翼","暗巷狡龙","寒银绝手","蒙面怪客",
           "超远射程","无视防御","禁疗","单体物理攻击","迦洛克","洛克什","阿玫莉亚","加洛韦","Galloway","Garroq","Rokesh"]
for tag,p in (("OURS-CN", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d"),
              ("NEW-CN",  r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")):
    pool = pool_of(p)
    print("=====", tag, len(pool))
    for n in NEEDLES:
        hits = [i for i,s in enumerate(pool) if s and n in s]
        print("   %-10s %d %s" % (n, len(hits), hits[:3]))
