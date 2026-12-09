# -*- coding: utf-8 -*-
import json, io, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
cfg = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
g = cfg['tables']['Growing']
print('Growing hdr', g['hdr'])
bases = set()
for r in g['rows']:
    bases.add(r[0])
print('Growing baseIds', len(bases))
for b in (2346, 2366, 2371, 2376, 2383, 2390, 2432, 2434, 2435, 2437, 2440, 2446, 2447, 2449, 2461, 26501):
    print(' ', b, 'in Growing:', b in bases)
print()
print('Growing rows for 2376:', [r for r in g['rows'] if r[0]==2376][:3])
print('Growing rows for 2346:', [r for r in g['rows'] if r[0]==2346][:3])