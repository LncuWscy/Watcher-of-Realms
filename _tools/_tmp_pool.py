# -*- coding: utf-8 -*-
"""查「白夫人」是哪个英雄，以及远古池配置。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg, gacha

# 远古池
pools = hero_cfg._rows('Lottery')
print("Lottery 行数:", len(pools))
print("字段:", sorted(pools[0].keys())[:25])
print()
for r in pools:
    pid = r.get('PoolId') or r.get('m_PoolId') or r.get('ID')
    nm = r.get('m_mName') or r.get('m_Name') or ''
    print("  pool=%-6s name=%s" % (pid, str(nm)[:30]))
