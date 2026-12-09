# -*- coding: utf-8 -*-
import json, io
d = json.load(io.open(r'D:\Yx\WOR\saves\save.json', encoding='utf-8'))
print('heroes type', type(d['heroes']), 'len', len(d['heroes']))
h = d['heroes']
if isinstance(h, dict):
    print('keys', list(h)[:5])
    k0 = list(h)[0]
    print('sample', k0, json.dumps(h[k0], ensure_ascii=False)[:400])
elif isinstance(h, list):
    print('sample', json.dumps(h[0], ensure_ascii=False)[:400])