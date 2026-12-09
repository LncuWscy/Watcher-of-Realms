# -*- coding: utf-8 -*-
import os, json
d = json.load(open(r'D:\Yx\WOR\_docs\asset_diff.json', encoding='utf-8'))
for k in d['added']:
    if k.startswith('Videos') or k.startswith('Scenes'):
        print('ADDED', k)
print('---')
for k in d['removed']:
    if k.startswith('Videos') or k.startswith('Scenes'):
        print('REMOVED', k)