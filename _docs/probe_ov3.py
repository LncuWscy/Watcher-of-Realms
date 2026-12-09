# -*- coding: utf-8 -*-
import json, io
P = r'D:\Yx\WOR\_docs\fastidious\hero_overrides.json'
d = json.load(io.open(P, encoding='utf-8'))
print(json.dumps(d.get('_note'), ensure_ascii=False, indent=1))
print(json.dumps(d.get('_why'), ensure_ascii=False, indent=1))
print(json.dumps(d.get('_source'), ensure_ascii=False, indent=1))
print('detail keys', list((d.get('detail') or {}).keys())[:10])
h = d['heroes']
print(json.dumps(h['2439'], ensure_ascii=False)[:800])