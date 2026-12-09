# -*- coding: utf-8 -*-
"""彻底检查 baseId 2371 的所有配置与资源。"""
import sys, os
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg

u = hero_cfg._unit().get(2371)
print("Unit 2371:", "存在" if u else "不存在")
if u:
    for k in ('ID','m_Camp','m_Quality','m_Profession','m_FactionKing',
              'm_FactionKingSkillList','m_Grow','m_HeroAllSkin','m_HeroAdvancedSkin'):
        print("   %-24s %r" % (k, u.get(k)))
    # 打印所有非空字段名
    print()
    print("   全部非空字段:", [k for k, v in u.items() if v not in (None, '', 0, '0', [])])

# Growing 配置（升级曲线）
import json
try:
    grow = hero_cfg.growing(2371) if hasattr(hero_cfg, 'growing') else None
    print()
    print("Growing 2371:", grow if grow else "无")
except Exception as e:
    print("growing err:", e)
