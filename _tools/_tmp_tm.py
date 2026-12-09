# -*- coding: utf-8 -*-
"""找出客户端保存编队用的 CS 协议。"""
import json, re
d = json.load(open(r"D:\Yx\WOR\_docs\proto_all.json", encoding='utf-8'))
for k, v in sorted(((int(a), b) for a, b in d.items())):
    n = str(v.get('name',''))
    if 'Team' in n or 'Formation' in n or 'Embattle' in n:
        print("%-6d %-46s %s" % (k, n, [f.get('name') for f in (v.get('fields') or [])]))
