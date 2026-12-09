
# -*- coding: utf-8 -*-
import zlib, struct
M=0xFFFFFFFF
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
def fnv1a(b):
    h=2166136261
    for c in b: h=((h^c)*16777619)&M
    return h
def djb2(b):
    h=5381
    for c in b: h=(h*33+c)&M
    return h
bases = {'crc32': lambda b: zlib.crc32(b)&M, 'fnv1a': fnv1a, 'djb2': djb2,
         'sum': lambda b: sum(b)&M, 'xor': lambda b: (lambda x: x)(__import__('functools').reduce(lambda a,c:a^c,b,0))}
for bn, bf in bases.items():
    for enc in ('utf-8','utf-16-le'):
        salts = set()
        for s,v in P:
            salts.add((bf(s.encode(enc)) ^ v) & M)
        print("%-7s %-9s distinct salts: %d %s" % (bn, enc, len(salts), list(salts)[:3]))
