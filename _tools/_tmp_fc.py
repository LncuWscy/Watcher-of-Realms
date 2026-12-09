# -*- coding: utf-8 -*-
"""patch _pick_in_tier 强制返回 2371，走完整 10701 链路。"""
import sys, os, tempfile, traceback
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_fc_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import gacha, handlers, proto2
from sdp import w_sbeg, w_pos, w_send

gamedata.add_item(37, 999)
gamedata.flush()
gamedata.doc()['heroes'] = []
gamedata.flush()

# 强制抽到 2371
orig_pick = gacha._pick_in_tier
def fake_pick(p, q):
    return (20371, 2371, 5, 1)
gacha._pick_in_tier = fake_pick

try:
    cs = w_sbeg(0) + w_pos(0, 40001) + w_pos(1, 1) + w_send(0)
    ctx = {"cs": cs, "seq": 1}
    body, label = handlers.h_lottery(ctx)
    print("label:", label)
    print("body len:", len(body) if body else 0)
    hs = [h for h in gamedata.heroes() if int(h.get('iBaseId') or 0) == 2371]
    print("存档 2371 实例:", hs)
    # 检查 pushes
    print("ctx keys:", [k for k in ctx if 'push' in k.lower() or 'hero' in k.lower()])
except Exception:
    traceback.print_exc()
finally:
    gacha._pick_in_tier = orig_pick
