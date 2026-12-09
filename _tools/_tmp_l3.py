# -*- coding: utf-8 -*-
"""用真实存档队伍跑 _apply_team_battle_context，看领主技能下发结果。"""
import sys, json, os, tempfile
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_lord_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import shutil
shutil.copy2(r"D:\Yx\WOR\saves\save.json", os.environ["WOR_SAVE_PATH"])
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state.load(); gamedata._D = None; gamedata.load()

import handlers, hero_cfg
d = gamedata.doc()
teams = d.get('teams') or {}
print("存档里的编队:", list(teams.keys())[:6])
for tid, members in list(teams.items())[:3]:
    print("  team %s: %d 人" % (tid, len(members or [])))
    for m in (members or [])[:6]:
        print("      ", m)

# 当前队伍
cur = d.get('team') or {}
print()
print("current_team_id:", cur.get('current_team_id'), "heroes:", len(cur.get('heroes') or []))
