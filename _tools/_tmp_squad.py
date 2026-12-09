# -*- coding: utf-8 -*-
"""核对：mmLordSkill 是 map<squadId, group>。一个队伍最多几个领主？
   查 Squad 数量上限与 iLordPosition 的取值。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg

rows = hero_cfg._rows('CommonConfig')
for r in rows:
    k = str(r.get('m_Config') or '')
    if any(x in k for x in ('Squad', 'squad', 'Lord', 'Formation')):
        print("%-46s %r" % (k, r.get('m_Paramter')))
