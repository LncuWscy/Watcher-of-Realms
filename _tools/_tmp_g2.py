# -*- coding: utf-8 -*-
"""Growing 用 m_ID 作键（对应 Unit.m_Grow）。查 2371 的 m_Grow=1。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg

rows = hero_cfg._rows('Growing')
byid = {}
for r in rows:
    i = int(r.get('m_ID') or 0)
    byid.setdefault(i, []).append(int(r.get('m_StarLevel') or 0))

print("Growing 的 m_ID 数:", len(byid))
print("m_ID=1 的星级:", sorted(byid.get(1, [])))
print()
# 2371 的 m_Grow
u = hero_cfg._unit().get(2371)
print("Unit 2371 m_Grow =", u.get('m_Grow'))
print("对应 Growing 星级:", sorted(byid.get(int(u.get('m_Grow') or 0), [])))
print()
# 对照一个正常英雄 2005
u2 = hero_cfg._unit().get(2005)
print("Unit 2005 m_Grow =", u2.get('m_Grow'), " 星级:", sorted(byid.get(int(u2.get('m_Grow') or 0), [])))
