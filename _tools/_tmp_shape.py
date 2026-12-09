# -*- coding: utf-8 -*-
"""查游戏设计：一个 squad 能有几个领主？
   iLordPosition 是「位置」还是「标记」？看协议注释与客户端语义。"""
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg, json

# 1) 看 mmLordSkill 的协议 shape：map<squadId, skillId>
d = json.load(open(r"D:\Yx\WOR\_docs\proto_all.json", encoding='utf-8'))
# 找含 mmLordSkill 的协议
for k, v in d.items():
    s = json.dumps(v, ensure_ascii=False)
    if 'mmLordSkill' in s:
        for f in (v.get('fields') or []):
            if 'Lord' in f.get('name',''):
                print("%-6s %-40s %s" % (k, v.get('name'), f))
print()
# 2) 看 battle_build 里的类型注释
import battle_build
print("battle_build 里的 lord 字段类型:")
print("  mmLordSkill (tag13) = Struct（map:10 → map:8,8 两层）")
print("  mmLordSkillLevel (tag19) = Struct")
