# -*- coding: utf-8 -*-
import sys, os, tempfile
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_f2371_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import gacha

gamedata.add_item(37, 999999)
gamedata.flush()

found = None
for i in range(4000):
    r = gacha.draw(40001, 1, free=False)
    for h in (r.get('heroes') or []):
        if int(h.get('iBaseId') or 0) == 2371:
            found = (i, h, r)
            break
    if found:
        break

if found:
    i, h, r = found
    print("第 %d 抽抽到 2371:" % i)
    print("  英雄数据:", h)
    print("  got:", r.get('got'))
    print("  newBase:", r.get('newBase'))
    print("  全部 heroes:", r.get('heroes'))
else:
    print("4000 抽都没出 2371 —— 说明它根本不在这个池的掉率里")
