# -*- coding: utf-8 -*-
"""在 Unit 表里找可能是「白夫人」的英雄（靠 id/称号字段）。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg, json

units = hero_cfg._rows('Unit')
print("Unit 行数:", len(units))
print("字段:", sorted(units[0].keys())[:40])
print()
# 找带 m_mName 的
withname = [u for u in units if u.get('m_mName')]
print("有名字的:", len(withname))
for u in withname[:5]:
    print("   id=%s name=%r" % (u.get('ID'), u.get('m_mName')))
