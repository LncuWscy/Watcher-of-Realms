# -*- coding: utf-8 -*-
import json, io
M = 0xFFFFFFFF
pairs = json.load(io.open(r'D:\Yx\WOR\_docs\key_hash_pairs.json', encoding='utf-8'))
sub = [(k, v) for k, v in pairs if k.startswith('Unit_mHeroDesignation_') or k.startswith('Unit_mName_')]
print('sample', len(sub))

def poly(s, B, seed=0, right=True):
    h = seed
    if right:
        for ch in s: h = (h * B + ord(ch)) & M
    else:
        for ch in reversed(s): h = (h * B + ord(ch)) & M
    return h

cands = [1, M, (1 << 31) + 1, (1 << 31) - 1]
for B in cands:
    for seed in (0, 5381, 1):
        for right in (True, False):
            ok = sum(1 for k, v in sub if poly(k, B, seed, right) == v)
            if ok: print('B=%d seed=%d right=%s hits=%d/%d' % (B, seed, right, ok, len(sub)))
