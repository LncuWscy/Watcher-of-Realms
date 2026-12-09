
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
def rotl(x,r): return ((x<<r)|(x>>(32-r)))&M
def murmur2(d, seed=0):
    m=0x5bd1e995; r=24; h=(seed ^ len(d))&M; i=0; n=len(d)
    while n-i>=4:
        k=struct.unpack_from('<I',d,i)[0]
        k=(k*m)&M; k^=k>>r; k=(k*m)&M
        h=(h*m)&M; h^=k; i+=4
    rem=n-i
    if rem==3: h^=d[i+2]<<16
    if rem>=2: h^=d[i+1]<<8
    if rem>=1:
        h^=d[i]; h=(h*m)&M
    h^=h>>13; h=(h*m)&M; h^=h>>15
    return h
def murmur3(d, seed=0):
    c1=0xcc9e2d51; c2=0x1b873593; h=seed; L=len(d); nb=L//4
    for i in range(nb):
        k=struct.unpack_from('<I',d,i*4)[0]
        k=(k*c1)&M; k=rotl(k,15); k=(k*c2)&M
        h^=k; h=rotl(h,13); h=(h*5+0xe6546b64)&M
    tail=d[nb*4:]; k=0
    if len(tail)>=3: k^=tail[2]<<16
    if len(tail)>=2: k^=tail[1]<<8
    if len(tail)>=1:
        k^=tail[0]; k=(k*c1)&M; k=rotl(k,15); k=(k*c2)&M; h^=k
    h^=L; h^=h>>16; h=(h*0x85ebca6b)&M; h^=h>>13; h=(h*0xc2b2ae35)&M; h^=h>>16
    return h
def xxh32(d, seed=0):
    P1=2654435761;P2=2246822519;P3=3266489917;P4=668265263;P5=374761393
    n=len(d); i=0
    if n>=16:
        v1=(seed+P1+P2)&M; v2=(seed+P2)&M; v3=seed&M; v4=(seed-P1)&M
        while i<=n-16:
            def rnd(v,off):
                x=struct.unpack_from('<I',d,off)[0]
                v=(v+x*P2)&M; v=rotl(v,13); return (v*P1)&M
            v1=rnd(v1,i); v2=rnd(v2,i+4); v3=rnd(v3,i+8); v4=rnd(v4,i+12); i+=16
        h=(rotl(v1,1)+rotl(v2,7)+rotl(v3,12)+rotl(v4,18))&M
    else: h=(seed+P5)&M
    h=(h+n)&M
    while i<=n-4:
        h=(h+struct.unpack_from('<I',d,i)[0]*P3)&M; h=(rotl(h,17)*P4)&M; i+=4
    while i<n:
        h=(h+d[i]*P5)&M; h=(rotl(h,11)*P1)&M; i+=1
    h^=h>>15; h=(h*P2)&M; h^=h>>13; h=(h*P3)&M; h^=h>>16
    return h
ENCS = {'u8': lambda s: s.encode('utf-8'), 'u16le': lambda s: s.encode('utf-16-le'), 'u16be': lambda s: s.encode('utf-16-be')}
SEEDS = [0,1,2,3,4,5,7,13,31,33,131,5381,65599,16777619,2166136261,0x9747b28c,0xdeadbeef,0x811c9dc5,0x12345678,0xABCDEF01]
fns = {'murmur2':murmur2,'murmur3':murmur3,'xxh32':xxh32}
found=[]
s0,v0 = P[0]
for fn,f in fns.items():
    for en,ef in ENCS.items():
        d0 = ef(s0)
        for sd in SEEDS:
            if f(d0, sd) == v0:
                ok = all(f(ef(s), sd)==v for s,v in P)
                found.append((fn,en,sd,ok))
print("candidates on pair0:", found)
# also try hashing with trailing NUL / BOM
extra = {}
for en,ef in ENCS.items():
    extra[en+'+nul'] = lambda s,e=ef: e(s)+ (b'\x00\x00' if 'u16' in en else b'\x00')
print("done")
