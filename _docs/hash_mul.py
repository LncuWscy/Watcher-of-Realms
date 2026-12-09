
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
def poly(codes, mul, seed=0):
    h = seed
    for c in codes: h = (h*mul + c) & M
    return h
def u8(s): return list(s.encode('utf-8'))
def u16(s):
    b=s.encode('utf-16-le'); return [b[i]|(b[i+1]<<8) for i in range(0,len(b),2)]
best=[]
for mul in list(range(2,1100)) + [1313,65599,16777619,1000003,1099511628211 & M, 0x01000193]:
    for seed in (0, 5381, 1, 7, 131):
        for en,ef in (('u8',u8),('u16',u16)):
            ok = sum(1 for s,v in P if poly(ef(s), mul, seed)==v)
            if ok>=2: best.append((ok,mul,seed,en))
best.sort(reverse=True)
print(best[:10] if best else "no mul found")
