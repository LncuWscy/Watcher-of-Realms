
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
    kv={}
    for j,(off,k) in enumerate(ents):
        end = ents[j+1][0] if j+1<len(ents) else C
        if end-off!=4: continue
        idx = struct.unpack_from("<I", b, off)[0]
        kv[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return lay, kv

lay, cn = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
print("pool", len(lay['pool']), "keys", len(cn))
pool = lay['pool']
for needle in ("阿玫莉亚","阿梅莉亚","迦洛克","加洛克","罗克什","洛克什","加洛韦","蒙面怪客","寒银绝手","追命苍翼","暗巷狡龙"):
    hits=[(i,s) for i,s in enumerate(pool) if s and needle in s]
    print(needle, len(hits), [(i,s[:40]) for i,s in hits[:3]])
