
# -*- coding: utf-8 -*-
PAIRS = [
 ('Skill_mBuffName_234899_3', 825700606),
 ('Skill_mBuffName_243501_2', 3735668461),
 ('Skill_mBuffName_5004119_1', 2450646081),
 ('Skill_mSkillName_3991894_1', 1355693380),
 ('Skill_mSkillSimpleDesc_228999_2', 2563513623),
 ('Skill_mSkillSimpleDesc_228999_3', 2563513624),
 ('Skin_mSourceDesc_19030000', 2870007203),
 ('Skin_mSourceDesc_19040000', 2870001691),
 ('Skin_mSourceDesc_19041000', 161321312),
 ('Skin_mSourceDesc_19051000', 161320290),
 ('Story_mHeroName_903600101_2', 1038779108),
]
def s32(x):
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x & 0x80000000 else x
def il2cpp_hash(s):
    chars = [ord(c) for c in s]  # UTF-16 code units (BMP only here)
    h1 = s32((5381 << 16) + 5381)
    h2 = h1
    i = 0
    L = len(chars)
    while L > 2:
        h1 = s32(((h1 << 5) + h1) ^ chars[i])
        h2 = s32(((h2 << 5) + h2) ^ chars[i+1])
        i += 2; L -= 2
    if L > 0:
        h1 = s32(((h1 << 5) + h1) ^ chars[i])
    return s32(h1 + s32(h2 * 1566083941))
for s,v in PAIRS[:4]:
    print(s, "->", il2cpp_hash(s)&0xFFFFFFFF, "want", v, "MATCH" if (il2cpp_hash(s)&0xFFFFFFFF)==v else "")
