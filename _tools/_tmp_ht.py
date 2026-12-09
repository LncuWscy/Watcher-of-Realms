# -*- coding: utf-8 -*-
"""核对 CmdHeroTeam 的字段定义。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import proto2
try:
    f = proto2.struct_fields("CmdHeroTeam")
    print("CmdHeroTeam 字段:")
    for x in f: print("   ", x)
except Exception as e:
    print("ERR:", e)
print()
# 也看 10403 的 mTeam 元素类型
import json
d = json.load(open(r"D:\Yx\WOR\_docs\proto_all.json", encoding='utf-8'))
for k, v in d.items():
    if 'HeroTeam' in str(v.get('name','')):
        print(k, v.get('name'), [f.get('name') for f in (v.get('fields') or [])])
