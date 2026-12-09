# -*- coding: utf-8 -*-
import json, io
d = json.load(io.open(r'D:\Yx\WOR\saves\save.json', encoding='utf-8'))
hb = d.get('hero_bag') or {}
print('hero_bag keys', list(hb.keys()) if isinstance(hb, dict) else type(hb))
print('hero_bag', json.dumps(hb, ensure_ascii=False)[:500])
heroes = d.get('heroes') or []
print('heroes', len(heroes))
if heroes:
    print('sample', json.dumps(heroes[0], ensure_ascii=False)[:300])