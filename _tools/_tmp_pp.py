# -*- coding: utf-8 -*-
"""直接 patch gacha 的抽选函数，强制让 2371 中奖。"""
import sys, os, tempfile, traceback
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_pp_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import gacha, handlers

gamedata.add_item(37, 999)
gamedata.flush()

# 清空已有英雄，让 2371 是新的
doc = gamedata.doc()
doc['heroes'] = []
gamedata.flush()

# 找出 draw 内部用的抽选函数
cands = [n for n in dir(gacha) if 'pick' in n.lower() or 'roll' in n.lower() or 'weight' in n.lower()]
print("候选函数:", cands)

# 直接调用 gacha 的抽选核心
import inspect
for n in cands:
    fn = getattr(gacha, n)
    if callable(fn):
        try:
            print("  %s%s" % (n, inspect.signature(fn)))
        except Exception:
            pass
