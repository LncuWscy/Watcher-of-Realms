# -*- coding: utf-8 -*-
import json, collections, os
d = json.load(open(r'D:\Yx\WOR\_docs\asset_diff.json', encoding='utf-8'))
ch = d['changed']
print('changed', len(ch))
print('by top dir:', dict(sorted(collections.Counter(k.split(os.sep)[0] for k in ch).items())))
print()
print('--- Document / lua / BytesData in changed? ---')
for k in ch:
    if 'Document' in k or 'lua' in k or 'BytesData' in k or 'version' in k:
        print('  ', k)
print()
print('--- sample changed Art ---')
for k in [x for x in ch if x.startswith('Art')][:15]: print('  ', k)
print()
print('--- sample changed UI ---')
for k in [x for x in ch if x.startswith('UI')][:15]: print('  ', k)
