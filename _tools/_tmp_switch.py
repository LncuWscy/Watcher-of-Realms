# -*- coding: utf-8 -*-
"""验证：换不同领主，技能是否跟着变。"""
import sys, os, tempfile
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_sw_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import handlers, hero_cfg

cases = [(101560, 2422), (101565, 2028), (101597, 2012), (101688, 2159), (101699, 2249)]
print("逐个领主单独上阵（squad 1）：")
for hid, base in cases:
    team = [{"iHeroId": hid, "iSquadId": 1, "iLordPosition": 1}]
    fights = [{"iHeroId": hid, "iBaseId": base, "iAwakeningFlag": 0}]
    ls, ll = handlers._apply_team_battle_context(fights, team, 10001)
    grp = (hero_cfg._unit().get(base) or {}).get('m_FactionKingSkillList')
    print("  hero %-8s base %-5s => 下发 group %s (技能组)  等级 %s" % (
        hid, base, ls.get(10001, {}).get(1), ll.get(10001, {}).get(1)))
