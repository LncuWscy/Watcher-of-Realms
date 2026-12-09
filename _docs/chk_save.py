# -*- coding: utf-8 -*-
import json, io, os
p = r'D:\Yx\WOR\saves\save.json'
d = json.load(io.open(p, encoding='utf-8'))
def walk(o, path=''):
    if isinstance(o, dict):
        for k, v in o.items():
            if 'bagcap' in k.lower() or 'bagCap' in k: print(path + '/' + k, '=', v)
            walk(v, path + '/' + k)
walk(d)
print()
heroes = d.get('heroes') or d.get('m_Heroes') or []
print('hero list len', len(heroes) if isinstance(heroes, list) else 'n/a')
print('top keys', list(d.keys())[:25])