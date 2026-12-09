# -*- coding: utf-8 -*-
"""查 battle_hero 里 iLordPosition 的用法，判断它是位置还是标记。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import battle_build

# 看 hero_fight 里怎么写 iLordPosition
src = open(r"D:\Yx\WOR\WOR_Offline\server\battle_build.py", encoding='utf-8').read()
import re
for m in re.finditer(r'iLordPosition', src):
    s = m.start()
    print(src[max(0,s-200):s+160].replace('\n', ' | ')[:330])
    print('---')
