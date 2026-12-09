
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
    name,b = grab(p)
    lay = E.parse_layout(b)
    C,dbs,ec = lay['C'],lay['dbs'],lay['ec']
    per = dbs//ec
    ents=[]
    for i in range(ec):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        ents.append((off,k))
    ents.sort()
    kv = {}
    for j,(off,k) in enumerate(ents):
        end = ents[j+1][0] if j+1<len(ents) else C
        if end-off != 4: continue
        idx = struct.unpack_from("<I", b, off)[0]
        kv[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return lay, kv

cn_lay, cn = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
print("CN keys", len(cn))
for needle in ("Garroq","Rokesh","Galloway","Amelia","凛冬荆棘","踏风贯林","白银之歌游骑"):
    hits = [(k,v) for k,v in cn.items() if v and needle in v]
    print(" CN", needle, len(hits), hits[:3])
en_lay, en = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
print("EN keys", len(en))
for needle in ("Garroq","Rokesh","Galloway","Amelia"):
    hits = [(k,v) for k,v in en.items() if v and needle in v]
    print(" EN", needle, len(hits), hits[:3])
