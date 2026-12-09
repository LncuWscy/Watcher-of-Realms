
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
def enc_u8(s): return [c for c in s.encode('utf-8')]
def enc_u16(s): 
    b = s.encode('utf-16-le')
    return [b[i] | (b[i+1]<<8) for i in range(0,len(b),2)]
ENCS = {'u8': enc_u8, 'u16': enc_u16}
def poly(chars, mul, seed, xor_mode):
    h = seed
    for c in chars:
        if xor_mode: h = ((h*mul) ^ c) & M
        else: h = (h*mul + c) & M
    return h
best=[]
for en, ef in ENCS.items():
    for mul in (33,31,37,131,1313,65599,16777619,1000003,16777619):
        for seed in (0,5381,1,131,7,17,2166136261):
            for xm in (False,True):
                hits = sum(1 for s,v in P if poly(ef(s), mul, seed, xm)==v)
                if hits: best.append((hits,en,mul,seed,xm))
best.sort(reverse=True)
print(best[:8] if best else "no poly hit")
# 也试：只对最后一段（数字）做处理 / 先去掉 table 前缀
def split_variants(s):
    parts = s.split('_')
    return {
      'full': s,
      'noTable': '_'.join(parts[1:]),
      'suffix2': '_'.join(parts[-2:]),
      'nosuffix': '_'.join(parts[:-1]),
      'concat': ''.join(parts),
      'lower': s.lower(),
    }
for name in ('full','noTable','suffix2','nosuffix','concat','lower'):
    for mul in (33,31,131):
        for seed in (0,5381):
            for xm in (False,True):
                hits = sum(1 for s,v in P if poly(enc_u8(split_variants(s)[name]), mul, seed, xm)==v)
                if hits: print("variant hit", name, mul, seed, xm, hits)
print("done")
