# -*- coding: utf-8 -*-
import json, io
P = r'D:\Yx\WOR\_docs\fastidious\hero_overrides.json'
d = json.load(io.open(P, encoding='utf-8'))
h = d['heroes']
print('heroes', len(h))
print('sample keys', list(h)[:5])
for k in ('2377','2380','2422','2439'):
    v = h.get(k) or {}
    print(k, v.get('name_cn'), '|', v.get('name_en'), '|', v.get('title_cn'))
print()
print('--- 有 name_cn 的 id 列表 ---')
print(sorted(h))