
# -*- coding: utf-8 -*-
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
def s32(x):
    x &= M
    return x - 0x100000000 if x & 0x80000000 else x

def netfx(chars, rot=True):
    h1 = s32((5381 << 16) + 5381); h2 = h1
    n = len(chars); i = 0
    while i < n:
        if rot: h1 = s32(s32((h1 << 5) + h1 + (h1 >> 27)) ^ chars[i])
        else:   h1 = s32(s32((h1 << 5) + h1) ^ chars[i])
        if i + 1 >= n: break
        if rot: h2 = s32(s32((h2 << 5) + h2 + (h2 >> 27)) ^ chars[i+1])
        else:   h2 = s32(s32((h2 << 5) + h2) ^ chars[i+1])
        i += 2
    return s32(h1 + s32(h2 * 1566083941)) & M

def to_units(s, enc):
    if enc == 'u16':
        b = s.encode('utf-16-le')
        return [b[i] | (b[i+1] << 8) for i in range(0, len(b), 2)]
    if enc == 'u16be':
        b = s.encode('utf-16-be')
        return [(b[i] << 8) | b[i+1] for i in range(0, len(b), 2)]
    return list(s.encode('utf-8'))

for rot in (True, False):
    for enc in ('u16','u16be','u8'):
        ok = sum(1 for s,v in P if netfx(to_units(s,enc), rot)==v)
        print("netfx rot=%s enc=%s hits=%d" % (rot, enc, ok))
print("sample:", netfx(to_units(P[3][0],'u16'), True), "want", P[3][1])
