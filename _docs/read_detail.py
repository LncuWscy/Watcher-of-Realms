# -*- coding: utf-8 -*-
import json, io
d = json.load(io.open(r'D:\Yx\WOR\_docs\fastidious\hero_overrides.json', encoding='utf-8'))
det = d.get('detail', {})
print('detail keys', list(det))
h = det.get('2439')
print(json.dumps(h, ensure_ascii=False)[:3000])
