
# -*- coding: utf-8 -*-
import sys, struct, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
env = UnityPy.load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\Document.unity3d")
assets = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    assets[str(d.m_Name)] = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
t = delim.parse_table(assets["Unit"], name="Unit")
d, rows = t["dict"], t["rows"]
by = {}
for i,e in enumerate(d): by.setdefault(e["key"][0], []).append(i)
for hid in (2380, 2439, 2377, 2422, 2369, 2347, 2264):
    r = rows[by[hid][0]]
    print(hid, "m_mName=", repr(r.get("m_mName")), "| designation=", repr(r.get("m_mHeroDesignation")), "| skin", r.get("m_HeroAllSkin"))
