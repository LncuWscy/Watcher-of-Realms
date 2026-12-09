# -*- coding: utf-8 -*-
"""在远古池抽 300 次，统计出哪些英雄，找出异常。"""
import sys, os, tempfile, json, traceback
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_gacha_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import gacha

# 给足水晶
gamedata.add_item(37, 99999)
gamedata.flush()

from collections import Counter
got = Counter()
errors = []
for i in range(300):
    try:
        r = gacha.draw(40001, 1, free=False)
        # 从结果里取英雄
        heroes = r.get('heroes') or r.get('results') or []
        for h in heroes:
            hb = h.get('iBaseId') or h.get('base_id')
            if hb: got[hb] += 1
    except Exception as e:
        errors.append((i, repr(e)))
        if len(errors) > 5: break

print("抽出不同英雄:", len(got))
print("错误数:", len(errors))
for e in errors[:5]:
    print("   ", e)

# 检查这些英雄在 Unit 表里是否都有配置
import hero_cfg
units = hero_cfg._unit()
missing = [b for b in got if int(b) not in units]
print()
print("Unit 表里缺失的英雄:", missing)
print()
print("出现最多的:", got.most_common(8))
