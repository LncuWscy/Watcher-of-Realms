
# -*- coding: utf-8 -*-
import zlib, struct, hashlib
M = 0xFFFFFFFF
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
ENCS = {
 'utf8': lambda s: s.encode('utf-8'),
 'u16le': lambda s: s.encode('utf-16-le'),
 'u16be': lambda s: s.encode('utf-16-be'),
}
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
            for j,v in enumerate(('v1','v2','v3','v4')):
                pass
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
def fnv1a(d):
    h=2166136261
    for c in d: h=((h^c)*16777619)&M
    return h
def fnv1(d):
    h=2166136261
    for c in d: h=((h*16777619)&M)^c
    return h
def djb2(d,seed=5381,mul=33):
    h=seed
    for c in d: h=(h*mul+c)&M
    return h
def djb2x(d,seed=5381,mul=33):
    h=seed
    for c in d: h=((h*mul)^c)&M
    return h
def sdbm(d):
    h=0
    for c in d: h=(c+(h<<6)+(h<<16)-h)&M
    return h
def java(d):
    h=0
    for c in d: h=(31*h+c)&M
    return h
def elf(d):
    h=0
    for c in d:
        h=(h<<4)+c; g=h&0xF0000000
        if g: h^=g>>24
        h&=~g&M
    return h
def pjw(d):
    h=0
    for c in d:
        h=(h<<4)+c; g=h&0xF0000000
        if g:
            h^=g>>24; h&=~g&M
    return h
def ap(d):
    h=0xAAAAAAAA
    for i,c in enumerate(d):
        if i&1: h^=(~((h<<11)^c^(h>>5)))&M
        else: h^=((h<<7)^c*(h>>3))&M
    return h&M
def dek(d):
    h=len(d)
    for c in d: h=((h<<5)^(h>>27)^c)&M
    return h
def rs(d):
    a=63689; b=378551; h=0
    for c in d: h=(h*a+c)&M; a=(a*b)&M
    return h
def js(d):
    h=1315423911
    for c in d: h^=((h<<5)+c+(h>>2))&M
    return h&M
def crc32c(d):
    # reflected poly 0x82F63B78
    crc=0xFFFFFFFF
    for c in d:
        crc^=c
        for _ in range(8):
            crc=(crc>>1)^(0x82F63B78 if crc&1 else 0)
    return crc^0xFFFFFFFF
def netfx(d):  # .NET Framework string hash over utf16 code units
    h1=5381; h2=5381
    chars=[d[i]|(d[i+1]<<8) for i in range(0,len(d)-1,2)]
    i=0; L=len(chars)
    while L>2:
        h1=((h1<<5)+h1)^chars[i]; h1&=M
        h2=((h2<<5)+h2)^chars[i+1]; h2&=M
        i+=2; L-=2
    if L>0:
        h1=((h1<<5)+h1)^chars[i]; h1&=M
    return (h1 + h2*1566083941)&M
ALGOS = {
 'crc32': lambda d: zlib.crc32(d)&M, 'crc32c': crc32c, 'adler': lambda d: zlib.adler32(d)&M,
 'fnv1a': fnv1a, 'fnv1': fnv1,
 'djb2': djb2, 'djb2x': djb2x, 'djb2_31': lambda d: djb2(d,0,31), 'djb2x_31': lambda d: djb2x(d,0,31),
 'sdbm': sdbm, 'java': java, 'elf': elf, 'pjw': pjw, 'ap': ap, 'dek': dek, 'rs': rs, 'js': js,
 'murmur2': murmur2, 'murmur2_1': lambda d: murmur2(d,1),
 'murmur3': murmur3, 'murmur3_1': lambda d: murmur3(d,1),
 'xxh32': xxh32, 'netfx': netfx,
 'bkdr131': lambda d: djb2(d,0,131), 'bkdr1313': lambda d: djb2(d,0,1313), 'bkdr65599': lambda d: djb2(d,0,65599),
}
results=[]
for an, fn in ALGOS.items():
    for en, ef in ENCS.items():
        hits = sum(1 for s,v in PAIRS if fn(ef(s))==v)
        if hits: results.append((hits, an, en))
results.sort(reverse=True)
print("hits:", results[:8])
print("total algos", len(ALGOS)*len(ENCS))
