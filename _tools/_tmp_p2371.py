# -*- coding: utf-8 -*-
"""真抽卡：把远古池限定为只出 2371，看能否正常走完并编码。"""
import sys, os, tempfile, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_p2371_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import gacha, handlers, proto2

# 给水晶
gamedata.add_item(37, 99999)
gamedata.flush()

# 直接调 gacha.draw 看返回结构
r = gacha.draw(40001, 1, free=False)
print("draw 返回 keys:", list(r) if isinstance(r, dict) else type(r))
if isinstance(r, dict):
    for k, v in r.items():
        if k in ('heroes','items','reward','pushes'):
            print("  %s: %s" % (k, str(v)[:300]))
        else:
            print("  %s: %r" % (k, v))
