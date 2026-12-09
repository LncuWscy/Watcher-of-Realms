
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

def parse(tag,p):
    name,b = grab(p)
    lay = E.parse_layout(b)
    C,dbs,ec = lay['C'],lay['dbs'],lay['ec']
    per = dbs//ec
    ents=[]
    for i in range(ec):
        vals = struct.unpack_from("<%dI"%(per//4), b, C+8+per*i)
        ents.append(vals)
    print("===",tag,name,"size",len(b),"pool",len(lay['pool']),"ec",ec,"per",per,"flags2",lay['flags2'],"A",lay['A'])
    print("   first ents", ents[:5])
    return b, lay, ents, per

for tag,p in (("OURS", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d"),
              ("NEW",  r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")):
    b, lay, ents, per = parse(tag,p)
    keys = sorted(e[0] for e in ents)
    print("   key range", keys[:6], "...", keys[-6:], "count", len(keys))
