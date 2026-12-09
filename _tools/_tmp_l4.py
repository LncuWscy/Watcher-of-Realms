# -*- coding: utf-8 -*-
import sys, json, os, tempfile, shutil
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_l4_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
shutil.copy2(r"D:\Yx\WOR\saves\save.json", os.environ["WOR_SAVE_PATH"])
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state.load(); gamedata._D = None; gamedata.load()
import handlers, hero_cfg

d = gamedata.doc()
teams = d.get('teams') or {}

def show(name, members_raw):
    print("===", name)
    fights = []
    for m in (members_raw or []):
        hid = int(m[0])
        squad = int(m[1]) if len(m) > 1 else 1
        lord = int(m[2]) if len(m) > 2 else 0
        h = [x for x in gamedata.heroes() if int(x.get('iHeroId') or 0) == hid]
        if not h:
            print("    hero %s not owned" % hid); continue
        base = int(h[0].get('iBaseId') or 0)
        f = {"iHeroId": hid, "iBaseId": base,
             "iAwakeningFlag": int(h[0].get('iAwakeningFlag') or 0)}
        fights.append(f)
        print("    hero %-8s base=%-8s lordPos=%d  领主=%s faction=%d" % (
            hid, base, lord, hero_cfg.hero_lord_faction(base) > 0,
            hero_cfg.hero_lord_faction(base)))
    ls, ll = handlers._apply_team_battle_context(fights, members_raw or [], 10001)
    print("    => mmLordSkill:", ls)
    print("       level:", ll)
    print()

show("team 1", teams.get('1'))
show("team 4", teams.get('4'))
