# -*- coding: utf-8 -*-
"""直接走 h_lottery 全链路，用 patch 强制出 2371，看 10702 能否编码。"""
import sys, os, tempfile, json, traceback
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_h2371_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import gacha, handlers, proto2
from unittest.mock import patch

gamedata.add_item(37, 999)
gamedata.flush()

# 把 2371 的权重临时拉高
pools = gacha.pools()
heroes = pools[40001]['heroes']
orig = list(heroes)
new = []
for h in heroes:
    if h[1] == 2371:
        new.append((h[0], h[1], h[2], 100000))
    else:
        new.append((h[0], h[1], h[2], 1))
pools[40001]['heroes'] = new

try:
    from sdp import w_sbeg, w_pos, w_send
    cs = w_sbeg(0) + w_pos(0, 40001) + w_pos(1, 1) + w_send(0)
    ctx = {"cs": cs, "seq": 1}
    body, label = handlers.h_lottery(ctx)
    print("label:", label)
    print("body len:", len(body) if body else 0)
    if body:
        # 看抽到了谁
        print("body head:", body[:40].hex(' '))
    # 查存档新英雄
    hs = [h for h in gamedata.heroes() if int(h.get('iBaseId') or 0) == 2371]
    print("存档里有 2371:", len(hs))
    for h in hs[:2]:
        print("   ", h)
except Exception:
    traceback.print_exc()
finally:
    pools[40001]['heroes'] = orig
