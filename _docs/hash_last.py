
# -*- coding: utf-8 -*-
import struct, zlib, hashlib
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
def words(s, enc):
    b = s.encode(enc)
    b += b'\x00' * ((4 - len(b) % 4) % 4)
    return list(struct.unpack('<%dI' % (len(b)//4), b))
def djb2_words(ws, mul=33, seed=5381, xor=False):
    h = seed
    for w in ws:
        h = (((h*mul) ^ w) if xor else (h*mul + w)) & M
    return h
def fnv_words(ws, seed=2166136261):
    h = seed
    for w in ws:
        h = ((h ^ w) * 16777619) & M
    return h
res=[]
for enc in ('utf-16-le','utf-8','utf-32-le'):
    for mul in (33,31,131,65599):
        for seed in (0,5381):
            for xm in (False,True):
                ok = sum(1 for s,v in P if djb2_words(words(s,enc),mul,seed,xm)==v)
                if ok: res.append((ok,'words',enc,mul,seed,xm))
    ok = sum(1 for s,v in P if fnv_words(words(s,enc))==v)
    if ok: res.append((ok,'fnvwords',enc))
print(res[:6] if res else "no word-wise hit")
# digest windows, all offsets/endianness
algs = ['md5','sha1','sha256','sha512','blake2b','blake2s']
hits=[]
for s,v in P[:3]:
    for enc in ('utf-8','utf-16-le'):
        b=s.encode(enc)
        for a in algs:
            dg=getattr(hashlib,a)(b).digest()
            for off in range(0,len(dg)-3):
                for e in ('<','>'):
                    if struct.unpack(e+'I',dg[off:off+4])[0]==v:
                        hits.append((s,a,enc,off,e))
print("digest window hits:", hits[:5] if hits else "none")
