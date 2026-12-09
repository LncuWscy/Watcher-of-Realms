
# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
BASE = r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets"
cands = []
for root, dirs, files in os.walk(BASE):
    for f in files:
        if f.lower().startswith("atlas_skill") or f.lower().startswith("atlas_heros"):
            cands.append(os.path.join(root, f))
print("atlas files:", cands)
names = set()
for p in cands:
    try:
        env = UnityPy.load(p)
    except Exception as e:
        print("skip", p, e); continue
    for o in env.objects:
        if o.type.name == 'Sprite':
            d = o.read()
            nm = str(getattr(d, 'm_Name', ''))
            names.add(nm)
print("sprites", len(names))
for probe in ("skill_24390","skill_24391","skill_24392","skill_24393","skill_23690","skill_23691",
              "skill_23770","skill_23771","skill_23800","skill_23801","skill_24220","skill_24221"):
    print(probe, probe in names)
