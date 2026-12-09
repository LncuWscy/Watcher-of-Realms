# -*- coding: utf-8 -*-
"""查 CmdHeroData 字段，并用 2371 造真实 hero_data 看能不能编码。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import proto2
try:
    f = proto2.struct_fields("CmdHeroData")
    print("CmdHeroData 字段数:", len(f))
    for x in f: print("   ", x)
except Exception as e:
    print("ERR:", e)
