# -*- coding: utf-8 -*-
import json, io, os
P = r'D:\Yx\WOR\_docs\fastidious\hero_overrides.json'
d = json.load(io.open(P, encoding='utf-8'))
print('keys', sorted(d.keys())[:20], 'count', len(d))
for k in ('2377','2380','2422','2439','2901','2902','2903'):
    v = d.get(k)
    print(k, '->', (v or {}).get('name_cn'), '|', (v or {}).get('name_en'))