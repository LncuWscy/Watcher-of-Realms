# -*- coding: utf-8 -*-
"""验证：一支队伍里放多个领主，能不能下发多个技能？"""
import sys, os, tempfile, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_multi_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import handlers, hero_cfg

# 20 个领主里挑 3 个不同 group 的
lords = [(101560, 2422), (101565, 2028), (101597, 2012)]
for hid, base in lords:
    print("hero %s base %s group %s faction %s" % (
        hid, base, (hero_cfg._unit().get(base) or {}).get('m_FactionKingSkillList'),
        hero_cfg.hero_lord_faction(base)))

# 不同 squad 各一个领主
team = [
    {"iHeroId": 101560, "iSquadId": 1, "iLordPosition": 1},
    {"iHeroId": 101565, "iSquadId": 2, "iLordPosition": 1},
    {"iHeroId": 101597, "iSquadId": 3, "iLordPosition": 1},
]
fights = [{"iHeroId": h["iHeroId"], "iBaseId": b, "iAwakeningFlag": 0}
          for h, (hid, b) in zip(team, lords)]
print()
ls, ll = handlers._apply_team_battle_context(fights, team, 10001)
print("3 个领主 / 3 个 squad => mmLordSkill:", ls)
print("                       mmLordSkillLevel:", ll)
print()
# 同 squad 多个领主
team2 = [
    {"iHeroId": 101560, "iSquadId": 1, "iLordPosition": 1},
    {"iHeroId": 101565, "iSquadId": 1, "iLordPosition": 1},
    {"iHeroId": 101597, "iSquadId": 1, "iLordPosition": 1},
]
fights2 = [{"iHeroId": h["iHeroId"], "iBaseId": b, "iAwakeningFlag": 0}
           for h, (hid, b) in zip(team2, lords)]
ls2, ll2 = handlers._apply_team_battle_context(fights2, team2, 10001)
print("3 个领主 / 同 squad => mmLordSkill:", ls2)
