# -*- coding: utf-8 -*-
"""查客户端在没有 mmLordSkill 时的行为：看配置里是否有默认领主技能。"""
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg

# BattleCommonConfig 里有没有默认/兜底领主技能
rows = hero_cfg._rows('CommonConfig')
for r in rows:
    k = str(r.get('m_Config') or '')
    if 'Lord' in k or 'lord' in k:
        print("%-42s %r" % (k, r.get('m_Paramter')))
print()
# 闪电锤子 —— 找技能名里带锤的
skills = hero_cfg._rows('Skill')
print("Skill 行数:", len(skills))
