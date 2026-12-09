# -*- coding: utf-8 -*-
import json, io, itertools
M = 0xFFFFFFFF
P = [('Skill_mBuffName_234899_3', 825700606),
     ('Skill_mBuffName_243501_2', 3735668461),
     ('Skill_mBuffName_5004119_1', 2450646081),
     ('Skill_mSkillName_3991894_1', 1355693380),
     ('Skill_mSkillSimpleDesc_228999_2', 2563513623),
     ('Skill_mSkillSimpleDesc_228999_3', 2563513624),
     ('Skin_mSourceDesc_19030000', 2870007203),
     ('Skin_mSourceDesc_19040000', 2870001691),
     ('Skin_mSourceDesc_19041000', 161321312),
     ('Skin_mSourceDesc_19051000', 161320290),
     ('Story_mHeroName_903600101_2', 1038779108)]
pairs = json.load(io.open(r'D:\Yx\WOR\_docs\key_hash_pairs.json', encoding='utf-8'))
ALL = P + [(k, v) for k, v in pairs]

def poly(units, B, seed=0):
    h = seed
    for c in units: h = (h * B + c) & M
    return h

def u8(s): return list(s.encode('utf-8'))
def u16(s): return [ord(c) for c in s]

best = None
for enc, fn in (('u8', u8), ('u16', u16)):
    for seed in (0, 5381, 1):
        for B in range(2, 200000):
            if poly(fn(P[3][0]), B, seed) != P[3][1]:
                continue
            hits = sum(1 for s, v in ALL if poly(fn(s), B, seed) == v)
            print('CAND enc=%s seed=%d B=%d hits=%d/%d' % (enc, seed, B, hits, len(ALL)))
            if best is None or hits > best[0]: best = (hits, enc, seed, B)
print('best', best)
