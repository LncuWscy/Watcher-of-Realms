# -*- coding: utf-8 -*-
"""检查远古池全部英雄的技能配置。"""
import sys, os, tempfile
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_sk_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import gacha, hero_cfg

units = hero_cfg._unit()
pools = gacha.pools()
bases = sorted(set(h[1] for h in (pools[40001].get('heroes') or [])))

noskill = []
for b in bases:
    u = units.get(b) or {}
    lv = u.get('m_HeroSkillLevelupList') or []
    nl = u.get('m_HeroSkillNotLevelupList') or []
    rel = u.get('m_HeroSkillRelationLevel') or []
    if not lv and not nl and not rel:
        noskill.append(b)
print("远古池英雄:", len(bases))
print("三个技能字段全空的:", len(noskill))
print(noskill)
print()
# 2371 vs 2005
for b in (2371, 2005):
    u = units.get(b) or {}
    print("base %s:" % b)
    print("   m_HeroSkillLevelupList   =", u.get('m_HeroSkillLevelupList'))
    print("   m_HeroSkillNotLevelupList=", u.get('m_HeroSkillNotLevelupList'))
    print("   m_HeroSkillRelationLevel =", u.get('m_HeroSkillRelationLevel'))
