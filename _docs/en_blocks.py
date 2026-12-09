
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
name,b = grab(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
lay = E.parse_layout(b)
pool = lay['pool']
def find(v):
    return [i for i,s in enumerate(pool) if s == v]
for v in ("Garroq","Rorkesh","Galloway","Amelia Ainsworth","Serenity","Ysildra","Clavicus"):
    print(v, find(v))
print("--- dump 43660..43700")
for i in range(43660, 43700):
    print("%5d | %s" % (i, (pool[i] or '')[:100].replace(chr(10),' ')))
