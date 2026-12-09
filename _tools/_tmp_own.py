# -*- coding: utf-8 -*-
"""查存档：拥有几个领主英雄，有没有编进队伍。"""
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg

d = json.load(open(r"D:\Yx\WOR\saves\save.json", encoding='utf-8'))
p = d.get('player') or {}
heroes = p.get('heroes') or d.get('heroes') or []
print("拥有英雄:", len(heroes))

lords_owned = []
for h in heroes:
    base = int(h.get('iBaseId') or 0)
    fac = hero_cfg.hero_lord_faction(base)
    if fac > 0:
        grp = int((hero_cfg._unit().get(base) or {}).get('m_FactionKingSkillList') or 0)
        lords_owned.append((h.get('iHeroId'), base, fac, grp))
print("拥有领主:", len(lords_owned))
for x in lords_owned:
    print("   heroUid=%-8s base=%-8s faction=%-4d group=%d" % x)

print()
teams = p.get('teams') or {}
print("编队数:", len(teams))
for tid, mem in teams.items():
    if not mem: continue
    desc = []
    for m in mem:
        hid = int(m[0]) if m else 0
        lord = int(m[2]) if len(m) > 2 else 0
        desc.append("%d%s" % (hid, "(领主)" if lord else ""))
    print("   team %-9s: %s" % (tid, " ".join(desc)))
