# -*- coding: utf-8 -*-
import json, io
d = json.load(io.open(r'D:\Yx\WOR\_docs\hero_blocks.json', encoding='utf-8'))
for hid, rows in d.items():
    print('='*20, hid, len(rows))
    for r in rows:
        print('%d\t%s' % (r['idx'], (r['cn'] or '').replace('\n','\\n')))
