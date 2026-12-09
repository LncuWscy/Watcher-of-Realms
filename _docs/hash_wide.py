# -*- coding: utf-8 -*-
import zlib, struct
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

def rotl(x, r): return ((x << r) | (x >> (32 - r))) & M

def xxh32(data, seed=0):
    P1,P2,P3,P4,P5 = 2654435761,2246822519,3266489917,668265263,374761393
    n = len(data); i = 0
    if n >= 16:
        v1=(seed+P1+P2)&M; v2=(seed+P2)&M; v3=seed; v4=(seed-P1)&M
        while i <= n-16:
            for k in range(4):
                lane = struct.unpack_from('<I', data, i+k*4)[0]
                if k==0: v1 = (rotl((v1+lane*P2)&M,13)*P1)&M
                elif k==1: v2 = (rotl((v2+lane*P2)&M,13)*P1)&M
                elif k==2: v3 = (rotl((v3+lane*P2)&M,13)*P1)&M
                else: v4 = (rotl((v4+lane*P2)&M,13)*P1)&M
            i += 16
        h = (rotl(v1,1)+rotl(v2,7)+rotl(v3,12)+rotl(v4,18))&M
    else:
        h = (seed+P5)&M
    h = (h+n)&M
    while i <= n-4:
        h = (rotl((h + struct.unpack_from('<I',data,i)[0]*P3)&M, 17)*P4)&M
        i += 4
    while i < n:
        h = (rotl((h + data[i]*P5)&M, 11)*P1)&M
        i += 1
    h ^= h>>15; h = (h*P2)&M; h ^= h>>13; h = (h*P3)&M; h ^= h>>16
    return h

def murmur2(data, seed=0):
    m = 0x5bd1e995; r = 24
    h = (seed ^ len(data)) & M
    i = 0; n = len(data)
    while n - i >= 4:
        k = struct.unpack_from('<I', data, i)[0]
        k = (k*m)&M; k ^= k>>r; k = (k*m)&M
        h = (h*m)&M; h ^= k
        i += 4
    rem = n - i
    if rem == 3: h ^= data[i+2] << 16
    if rem >= 2: h ^= data[i+1] << 8
    if rem >= 1:
        h ^= data[i]; h = (h*m)&M
    h ^= h>>13; h = (h*m)&M; h ^= h>>15
    return h

def superfast(data):
    n = len(data); h = n; i = 0
    while n - i >= 4:
        h = (h + struct.unpack_from('<H', data, i)[0]) & M
        tmp = ((struct.unpack_from('<H', data, i+2)[0] << 11) ^ h) & M
        h = ((h << 16) ^ tmp) & M
        i += 4
        h = (h + (h >> 11)) & M
    rem = n - i
    if rem == 3:
        h = (h + struct.unpack_from('<H', data, i)[0]) & M
        h ^= (h << 16) & M
        h ^= data[i+2] << 18
        h = (h + (h >> 11)) & M
    elif rem == 2:
        h = (h + struct.unpack_from('<H', data, i)[0]) & M
        h ^= (h << 11) & M
        h = (h + (h >> 17)) & M
    elif rem == 1:
        h = (h + data[i]) & M
        h ^= (h << 10) & M
        h = (h + (h >> 1)) & M
    h ^= (h << 3) & M; h = (h + (h >> 5)) & M
    h ^= (h << 4) & M; h = (h + (h >> 17)) & M
    h ^= (h << 25) & M; h = (h + (h >> 6)) & M
    return h & M

def fnv1(d):
    h = 2166136261
    for c in d: h = ((h * 16777619) & M) ^ c
    return h

def ap(d):
    h = 0xAAAAAAAA
    for i, c in enumerate(d):
        if i & 1: h ^= (~((h << 11) ^ c ^ (h >> 5))) & M
        else: h ^= ((h << 7) ^ c * (h >> 3)) & M
        h &= M
    return h

def rs(d):
    a, b = 63689, 378551
    h = 0
    for c in d:
        h = (h * a + c) & M; a = (a * b) & M
    return h

def js(d):
    h = 1315423911
    for c in d: h ^= ((h << 5) + c + (h >> 2)) & M
    return h & M

def pjw(d):
    h = 0
    for c in d:
        h = (h << 4) + c
        g = h & 0xF0000000
        if g: h ^= g >> 24
        h &= ~g & M
    return h

def bkdr(d, seed=131):
    h = 0
    for c in d: h = (h * seed + c) & M
    return h

def dek(d):
    h = len(d)
    for c in d: h = ((h << 5) ^ (h >> 27) ^ c) & M
    return h

ALGOS = {
 'crc32': lambda d: zlib.crc32(d) & M,
 'adler32': lambda d: zlib.adler32(d) & M,
 'xxh32': xxh32,
 'murmur2': murmur2,
 'superfast': superfast,
 'fnv1': fnv1,
 'ap': ap, 'rs': rs, 'js': js, 'pjw': pjw,
 'bkdr131': bkdr, 'bkdr31': lambda d: bkdr(d, 31), 'bkdr1313': lambda d: bkdr(d, 1313),
 'dek': dek,
}
TRANS = {'raw': lambda s: s, 'lower': lambda s: s.lower(), 'upper': lambda s: s.upper()}
ENCS = {'u8': lambda s: s.encode('utf-8'), 'u16': lambda s: s.encode('utf-16-le')}
best = []
for an, af in ALGOS.items():
    for tn, tf in TRANS.items():
        for en, ef in ENCS.items():
            ok = sum(1 for s, v in P if af(ef(tf(s))) == v)
            if ok: best.append((ok, an, tn, en))
best.sort(reverse=True)
print('hits:', best[:8] if best else 'NONE')
