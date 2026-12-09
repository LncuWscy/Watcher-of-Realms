# -*- coding: utf-8 -*-
"""回归：加日志后功能不变。"""
import sys, os, tempfile
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_reg2_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import handlers

team = [{"iHeroId": 101560, "iSquadId": 1, "iLordPosition": 1}]
fights = [{"iHeroId": 101560, "iBaseId": 2422, "iAwakeningFlag": 0}]
ls, ll = handlers._apply_team_battle_context(fights, team, 10001)
print("有领主:", ls)
print()
team2 = [{"iHeroId": 101532, "iSquadId": 1, "iLordPosition": 0}]
fights2 = [{"iHeroId": 101532, "iBaseId": 2174, "iAwakeningFlag": 0}]
ls2, ll2 = handlers._apply_team_battle_context(fights2, team2, 10001)
print("无领主:", ls2)
