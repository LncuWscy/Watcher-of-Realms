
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
def kv(p):
    name,b = grab(p); lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    ents=[]
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        ents.append((off,k))
    ents.sort()
    out={}
    for j,(off,k) in enumerate(ents):
        end = ents[j+1][0] if j+1<len(ents) else C
        if end-off!=4: continue
        idx = struct.unpack_from("<I", b, off)[0]
        out[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return out

KEYS = {
 3538877572:"迦洛克(名字)", 1984368070:"英雄：迦洛克", 1096278050:"迦洛克魂石",
 585590550:"谢幕追偿(技能名)", 585590418:"暗幕合奏", 585590913:"无声剖解",
 1880666543:"黑翼围杀", 1880666609:"二重猎刑", 1880666675:"追猎本能",
 1414293188:"普攻描述", 1414293254:"终结技描述",
 3298770685:"洛克什", 213656965:"阿玫莉亚", 564458090:"蒙面怪客",
 3680040068:"瑟芮妮缇", 191641828:"伊希尔卓菈",
}
for tag,p in (("BAK154(1.6.39原始)", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d.bak154"),
              ("INSTALLED(合并后)", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")):
    d = kv(p)
    print("=====", tag, "keys", len(d))
    for k,label in KEYS.items():
        print("   %-16s %10d -> %s" % (label, k, "OK" if k in d else "**MISSING**"))
