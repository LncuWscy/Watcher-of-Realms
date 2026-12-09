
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
cn = pool_of(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
en = pool_of(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
print("=== CN pool 44430..44560")
for i in range(44430, 44561):
    if i < len(cn): print("%5d | %s" % (i, (cn[i] or '').replace(chr(10),' ')[:120]))
gi = [i for i,s in enumerate(en) if s == 'Garroq']
print("=== EN Garroq idx", gi)
if gi:
    a = gi[0]
    for i in range(max(0,a-40), min(len(en), a+60)):
        print("%5d | %s" % (i, (en[i] or '').replace(chr(10),' ')[:120]))
