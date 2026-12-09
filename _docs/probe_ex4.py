
# -*- coding: utf-8 -*-
import sys, struct, zlib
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
name,b = grab(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")
lay = E.parse_layout(b)
C,dbs,ec = lay['C'],lay['dbs'],lay['ec']
per = dbs//ec
ents=[]
for i in range(ec):
    vals = struct.unpack_from("<%dI"%(per//4), b, C+8+per*i)
    ents.append((vals[0], vals[1]))
keys = set(k for k,_ in ents)
print("keys", len(keys))
for i,s in enumerate(lay['pool']):
    print(i, repr(s)[:100])
