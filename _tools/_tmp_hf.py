# -*- coding: utf-8 -*-
"""在远古池强制抽 2371，看服务端下发的英雄数据。"""
import sys, os, tempfile, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_2371_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import gacha, hero_cfg

# 直接造一个 2371 的英雄实例，走 gamedata 的 hero_fights 看下发数据
import gamedata as G
h = {"iHeroId": 900001, "iBaseId": 2371, "iLevel": 1, "iStarLvl": 5,
     "iExp": 0, "iSublimLevel": 0, "iAwakeningFlag": 0, "iPotentialLevel": 0,
     "mSkillLevel": {}, "vEquipSlot": [], "iSkinId": 0}
doc = G.doc()
doc.setdefault('heroes', [])
doc['heroes'] = [x for x in doc['heroes'] if x.get('iHeroId') != 900001]
doc['heroes'].append(h)
G.flush()

try:
    f = G.hero_fights([900001])
    print("hero_fights OK:", len(f))
    for x in f:
        print("  ", {k: v for k, v in x.items() if k in
              ('iHeroId','iBaseId','iLevel','iStarLevel','iPower','iSkinId','mAttr','vSkills')})
except Exception as e:
    import traceback; traceback.print_exc()
