# -*- coding: utf-8 -*-
"""按 EN 块语义分类（name/desc/simple/other），再与 CN 块同位置配对。"""
import json, io, re
d = json.load(io.open(r'D:\Yx\WOR\_docs\hero_blocks.json', encoding='utf-8'))
for hid, rows in d.items():
    print('#'*8, hid, len(rows))
    for r in rows:
        en = (r['en'] or '')
        cn = (r['cn'] or '')
        kind = 'other'
        if en and len(en) < 40 and not en.endswith('.') and '<' not in en and '{' not in en:
            kind = 'name?'
        if en.startswith('Deals') or en.startswith('When') or en.startswith('While') or en.startswith('Upon') or en.startswith('After') or en.startswith('Increases') or en.startswith('Uses') or en.startswith('If ') or en.startswith('Within') or en.startswith('Each') or en.startswith('Attacks') or en.startswith('Gains') or en.startswith('Performs') or en.startswith('Raises') or en.startswith('Expands') or en.startswith('Launches') or en.startswith('Targets') or en.startswith('Every') or en.startswith('During') or en.startswith('Enters') or en.startswith('For '):
            kind = 'desc'
        if '+' in en and len(en) < 45 and ('%' in en or 'sec' in en):
            kind = 'simple'
        print('%d [%s] EN=%s || CN=%s' % (r['idx'], kind, en[:70].replace('\n',' '), cn[:50].replace('\n',' ')))
