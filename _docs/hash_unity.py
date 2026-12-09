# -*- coding: utf-8 -*-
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

def unity_add_rotate(s):
    h = 0
    for ch in s:
        c = ord(ch)
        h = (c + (h << 5) + (h >> 27)) & M
    return h
def unity_xor_rotate(s):
    h = 0
    for ch in s:
        h = ((h << 5) + h + (h >> 27)) ^ ord(ch)
        h &= M
    return h
def unity_add_rotate_u8(s):
    h = 0
    for c in s.encode('utf-8'):
        h = (c + (h << 5) + (h >> 27)) & M
    return h
for name, fn in (('add_rotate', unity_add_rotate), ('xor_rotate', unity_xor_rotate), ('add_rotate_u8', unity_add_rotate_u8)):
    ok = sum(1 for s, v in P if fn(s) == v)
    print('%-14s hits %d/%d  sample=%d want=%d' % (name, ok, len(P), fn(P[3][0]), P[3][1]))