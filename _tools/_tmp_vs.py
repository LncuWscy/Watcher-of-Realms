# -*- coding: utf-8 -*-
"""对比 2371 和 2005 的 vSkills 下发。"""
import sys, os, tempfile
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_vs_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import gamedata as G

doc = G.doc()
doc.setdefault('heroes', [])
for uid, base in ((900001, 2371), (900002, 2005)):
    h = {"iHeroId": uid, "iBaseId": base, "iLevel": 1, "iStarLvl": 5,
         "iExp": 0, "iSublimLevel": 0, "iAwakeningFlag": 0, "iPotentialLevel": 0,
         "mSkillLevel": {}, "vEquipSlot": [], "iSkinId": 0}
    doc['heroes'] = [x for x in doc['heroes'] if x.get('iHeroId') != uid]
    doc['heroes'].append(h)
G.flush()

for uid, base in ((900001, 2371), (900002, 2005)):
    f = G.hero_fights([uid])
    print("base %-6s vSkills=%s  len=%d" % (base, f[0].get('vSkills'), len(f[0].get('vSkills') or [])))
