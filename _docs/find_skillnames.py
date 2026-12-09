
# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def pool(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
        return E.parse_layout(b)['pool']
    return []
cn = pool(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
en = pool(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageEN.unity3d")
NEED = {
 "Galloway技能名": ["龙焰觉醒","灾炎余烬","鹰眼狙杀","致命破绽"],
 "Rokesh技能名": ["龙炎枪"],
 "Amelia技能名": [],
 "觉醒通用": ["觉醒","最大层数","弹射","施放后"],
}
for g, ns in NEED.items():
    for n in ns:
        a = [i for i,s in enumerate(cn) if s and n == s]
        print("%-14s %-8s CN-exact=%s" % (g, n, a[:6]))
# 搜 EN 侧
for n in ("Umbral State","Void Spark","Heroic Shot","Small Victories","Shadowflame Lance","Awaken"):
    a = [i for i,s in enumerate(en) if s and n == s]
    print("EN exact %-20s %s" % (n, a[:6]))
