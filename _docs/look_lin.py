# -*- coding: utf-8 -*-
import json, io, zlib, struct
M = 0xFFFFFFFF
pairs = json.load(io.open(r'D:\Yx\WOR\_docs\key_hash_pairs.json', encoding='utf-8'))
print('pairs', len(pairs))
# 先看线性规律
d = dict(pairs)
for i in range(2001, 2016):
    k = 'Unit_mHeroDesignation_%d' % i
    if k in d: print(k, d[k])
