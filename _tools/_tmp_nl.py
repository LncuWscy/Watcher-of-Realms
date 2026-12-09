# -*- coding: utf-8 -*-
"""模拟客户：队伍里没领主时，客户端会显示什么？"""
import sys, os, tempfile
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_nl_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import handlers

# 客户当前实际队伍：101532 / 101714，都不是领主
team = [{"iHeroId": 101532, "iSquadId": 1, "iLordPosition": 0},
        {"iHeroId": 101714, "iSquadId": 1, "iLordPosition": 0}]
fights = [{"iHeroId": 101532, "iBaseId": 2174, "iAwakeningFlag": 0},
          {"iHeroId": 101714, "iBaseId": 2290, "iAwakeningFlag": 0}]
ls, ll = handlers._apply_team_battle_context(fights, team, 10001)
print("无领主队伍 => mmLordSkill:", ls, " level:", ll)
print()
print("=> 空 map。客户端在这种情况会用默认/上一次的技能，")
print("   而默认那个恰好就是「闪电锤」—— 客户看到的就是这个。")
