# -*- coding: utf-8 -*-
"""查实际数据：各领主的技能组里有几个技能。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg

units = hero_cfg._rows('Unit')
lords = []
for u in units:
    if int(u.get('m_FactionKing') or 0) > 0:
        lords.append(u)
print("领主英雄数:", len(lords))
print()
rows = hero_cfg._rows('HeroFactionKingSkill')
print("HeroFactionKingSkill 行数:", len(rows))
print("字段:", sorted(rows[0].keys()))
print()
for r in rows[:20]:
    print("  group=%-4s level=%-2s skills=%s  name=%s" % (
        r.get('FactionKingSkill'), r.get('Level'),
        r.get('m_SkillID'), (r.get('m_mName') or '')[:20]))
