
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

def dump(p, tag):
    name,b = grab(p)
    lay = E.parse_layout(b)
    C,dbs,ec = lay['C'],lay['dbs'],lay['ec']
    per = dbs//ec
    ents=[]
    for i in range(ec):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        ents.append((off,k))
    ents.sort()
    print("===",tag,"size",len(b),"pool",len(lay['pool']),"ec",ec,"per",per)
    lens = {}
    for j,(off,k) in enumerate(ents):
        end = ents[j+1][0] if j+1<len(ents) else C
        lens[end-off] = lens.get(end-off,0)+1
    print("   row length histogram", lens)
    used=set()
    for j,(off,k) in enumerate(ents):
        end = ents[j+1][0] if j+1<len(ents) else C
        vals = struct.unpack_from("<%dI"%((end-off)//4), b, off) if (end-off)%4==0 else None
        idx = vals[0] if vals else None
        v = lay['pool'][idx] if idx is not None and idx < len(lay['pool']) else None
        used.add(idx)
        print("   %10d len=%d idx=%s %r" % (k, end-off, idx, (v or '')[:60]))
    print("   used pool idx", len(used), "of", len(lay['pool']))

dump(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d","OURS")
