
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
M = 0xFFFFFFFF
def s32(x):
    x &= M
    return x - 0x100000000 if x & 0x80000000 else x

def il2cpp(s, enc='utf16', seed=((5381<<16)+5381)):
    chars = list(s.encode(enc)) if enc!='utf16' else [ord(c) for c in s]
    h1 = s32(seed); h2 = s32(seed)
    i=0; L=len(chars)
    while L > 2:
        h1 = s32(((h1<<5)+h1) ^ chars[i])
        h2 = s32(((h2<<5)+h2) ^ chars[i+1])
        i+=2; L-=2
    if L>0: h1 = s32(((h1<<5)+h1) ^ chars[i])
    return s32(h1 + s32(h2*1566083941)) & M

def legacy(s, enc='utf16', mul=33, seed=0):
    chars = list(s.encode(enc)) if enc!='utf16' else [ord(c) for c in s]
    h = seed
    for c in chars: h = ((h*mul) ^ c) & M
    return h

def legacy_add(s, enc='utf16', mul=33, seed=0):
    chars = list(s.encode(enc)) if enc!='utf16' else [ord(c) for c in s]
    h = seed
    for c in chars: h = (h*mul + c) & M
    return h

cands = {}
for enc in ('utf16','utf-8','utf-16-le','latin-1'):
    for seed in (((5381<<16)+5381), 5381, 0):
        cands['il2cpp_%s_%d' % (enc, seed)] = (lambda s, e=enc, sd=seed: il2cpp(s, e, sd))
for enc in ('utf16','utf-8','utf-16-le'):
    for mul in (33, 31, 131, 1313, 65599, 16777619):
        for seed in (0, 5381, 2166136261):
            cands['legacy_%s_%d_%d'%(enc,mul,seed)] = (lambda s,e=enc,m=mul,sd=seed: legacy(s,e,m,sd))
            cands['legacyadd_%s_%d_%d'%(enc,mul,seed)] = (lambda s,e=enc,m=mul,sd=seed: legacy_add(s,e,m,sd))
best=[]
for name,f in cands.items():
    hits = sum(1 for s,v in PAIRS if f(s)==v)
    if hits: best.append((hits,name))
best.sort(reverse=True)
print(best[:10])
print("tested", len(cands))
# print first pair computed values for a few
for name in list(cands)[:5]:
    print(name, cands[name](PAIRS[0][0]), "want", PAIRS[0][1])
