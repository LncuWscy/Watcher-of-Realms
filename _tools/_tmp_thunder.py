# -*- coding: utf-8 -*-
"""找「闪电锤」相关技能，判断客户看到的是哪一个。"""
import sys, os
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import json, glob

# 在本地化表里搜
cands = glob.glob(r"D:\Yx\WOR\_docs\muf\*.bytes")
kw1 = "闪电".encode()
kw2 = "锤".encode()
hits = []
for p in cands:
    try:
        b = open(p, 'rb').read()
    except OSError:
        continue
    if kw1 in b or kw2 in b:
        hits.append(os.path.basename(p))
print("含「闪电」或「锤」的表:", hits[:20])
