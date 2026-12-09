# -*- coding: utf-8 -*-
"""对比 2371 与一个正常英雄的全部字段，找出唯一差异。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg

units = hero_cfg._unit()
a = units.get(2371)
b = units.get(2005)   # 正常英雄

print("2371 字段数:", len(a))
print("2005 字段数:", len(b))
print()
ka, kb = set(a), set(b)
print("2371 独有字段:", ka - kb)
print("2005 独有字段:", kb - ka)
print()
print("=== 值不同的字段 ===")
for k in sorted(ka & kb):
    va, vb = a.get(k), b.get(k)
    if va != vb:
        # 只打印差异明显且可能是问题的
        if k in ('m_Grow','m_Quality','m_Profession','m_FactionKing','m_FactionKingSkillList',
                 'm_HeroAllSkin','m_Type','m_ID','m_HeroSource','m_MinLevel'):
            print("  %-24s 2371=%r  2005=%r" % (k, va, vb))
