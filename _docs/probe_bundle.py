
# -*- coding: utf-8 -*-
import sys, struct, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

B = r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\Document.unity3d"
env = UnityPy.load(B)
assets = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    assets[str(d.m_Name)] = b
print("assets", len(assets))
for n in ("Skill","Awakening","Unit","HeroAdvanced","SkillLevelUp"):
    print(n, "present" if n in assets else "MISSING", len(assets.get(n,b"")))
t = delim.parse_table(assets["Skill"], name="Skill")
d = t["dict"]; rows = t["rows"]
by = {}
for i,e in enumerate(d): by.setdefault(e["key"][0], []).append(i)
print("Skill rows", len(d), "has 238001:", 238001 in by, "has 243901:", 243901 in by, "has 236901:", 236901 in by, "has 100101:", 100101 in by)
