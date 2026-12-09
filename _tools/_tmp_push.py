# -*- coding: utf-8 -*-
"""看抽卡时的推送：20008 / 20119 能否正常编码。"""
import sys, os, tempfile, traceback
sys.path.insert(0, r"D:\Yx\WOR\\WOR_Offline\\server".replace('\\\\','\\'))
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_push_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import gacha, handlers, builders, proto2
from sdp import w_sbeg, w_pos, w_send

gamedata.add_item(37, 999)
gamedata.flush()
gamedata.doc()['heroes'] = []
gamedata.flush()

orig = gacha._pick_in_tier
gacha._pick_in_tier = lambda p, q: (20371, 2371, 5, 1)

try:
    cs = w_sbeg(0) + w_pos(0, 40001) + w_pos(1, 1) + w_send(0)
    ctx = {"cs": cs, "seq": 1}
    body, label = handlers.h_lottery(ctx)
    # 手动构造推送看能否编码
    hs = [h for h in gamedata.heroes() if int(h.get('iBaseId') or 0) == 2371]
    if hs:
        h = hs[0]
        print("英雄实例:", h)
        print()
        # 20008
        try:
            b = builders.push_hero_data([{
                "iHeroId": h['iHeroId'], "iBaseId": h['iBaseId'],
                "iLevel": h['iLevel'], "iExp": 0,
                "iStarLevel": h['iStarLevel'], "iPower": h['iPower'],
                "iGetTime": h['iGetTime'], "mSkillLevel": {},
            }])
            print("20008 编码 OK:", len(b), "B")
            print("   hex:", b[:40].hex(' '))
        except Exception:
            print("20008 编码失败:")
            traceback.print_exc()
        # 20119
        try:
            b2 = builders.push_get_new_base_hero(2371)
            print("20119 编码 OK:", len(b2), "B ->", b2.hex(' '))
        except Exception:
            print("20119 失败:")
            traceback.print_exc()
finally:
    gacha._pick_in_tier = orig
