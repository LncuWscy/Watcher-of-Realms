# -*- coding: utf-8 -*-
"""查 49 个领主的 m_FactionKingSkillList 是否各不相同。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg

units = hero_cfg._rows('Unit')
lords = [u for u in units if int(u.get('m_FactionKing') or 0) > 0]
print("领主数:", len(lords))
print()
seen = {}
for u in lords:
    bid = int(u.get('m_EquipID') or u.get('ID') or 0)
    base = int(u.get('ID') or 0)
    group = int(u.get('m_FactionKingSkillList') or 0)
    fac = int(u.get('m_FactionKing') or 0)
    seen.setdefault(group, 0)
    seen[group] += 1
    print("  id=%-8s faction=%-4d group=%-8d" % (base, fac, group))
print()
print("不同 group 数:", len(seen))
for g, n in sorted(seen.items()):
    print("   group %-8d 用于 %d 个领主" % (g, n))
