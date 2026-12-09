# -*- coding: utf-8 -*-
import json, io, struct, zlib
M = 0xFFFFFFFF
M64 = 0xFFFFFFFFFFFFFFFF
pairs = [(k, v) for k, v in json.load(io.open(r'D:\Yx\WOR\_docs\key_hash_pairs.json', encoding='utf-8'))]
TAIL = [('Skill_mBuffName_234899_3', 825700606), ('Skill_mBuffName_243501_2', 3735668461),
        ('Skill_mBuffName_5004119_1', 2450646081), ('Skill_mSkillName_3991894_1', 1355693380),
        ('Skill_mSkillSimpleDesc_228999_2', 2563513623), ('Skin_mSourceDesc_19030000', 2870007203),
        ('Story_mHeroName_903600101_2', 1038779108)]
ALL = pairs + TAIL
print('total pairs', len(ALL))

def rotl(x, r, w=32):
    m = (1 << w) - 1
    return ((x << r) | (x >> (w - r))) & m

def xxh64(data, seed=0):
    P1,P2,P3,P4,P5 = 11400714785074694791,14029467366897019727,1609587929392839161,9650029242287828579,2870177450012600261
    n = len(data); i = 0
    if n >= 32:
        v1=(seed+P1+P2)&M64; v2=(seed+P2)&M64; v3=seed; v4=(seed-P1)&M64
        while i <= n-32:
            for k in range(4):
                lane = struct.unpack_from('<Q', data, i+k*8)[0]
                if k==0: v1 = (rotl((v1+lane*P2)&M64,31,64)*P1)&M64
                elif k==1: v2 = (rotl((v2+lane*P2)&M64,31,64)*P1)&M64
                elif k==2: v3 = (rotl((v3+lane*P2)&M64,31,64)*P1)&M64
                else: v4 = (rotl((v4+lane*P2)&M64,31,64)*P1)&M64
            i += 32
        h = (rotl(v1,1,64)+rotl(v2,7,64)+rotl(v3,12,64)+rotl(v4,18,64))&M64
    else:
        h = (seed+P5)&M64
    h = (h+n)&M64
    while i <= n-8:
        k1 = (rotl((struct.unpack_from('<Q',data,i)[0]*P2)&M64,31,64)*P1)&M64
        h ^= k1; h = (rotl(h,27,64)*P1+P4)&M64
        i += 8
    if i <= n-4:
        h ^= (struct.unpack_from('<I',data,i)[0]*P1)&M64
        h = (rotl(h,23,64)*P2+P3)&M64
        i += 4
    while i < n:
        h ^= (data[i]*P5)&M64
        h = (rotl(h,11,64)*P1)&M64
        i += 1
    h ^= h>>33; h = (h*P2)&M64; h ^= h>>29; h = (h*P3)&M64; h ^= h>>32
    return h

def fnv1a64(d):
    h = 14695981039346656037
    for c in d: h = ((h ^ c) * 1099511628211) & M64
    return h

def crc32_variants():
    out = {}
    for name, poly in (('std', 0xEDB88320), ('c', 0x82F63B78), ('koop', 0xEB31D82E)):
        out['crc_'+name] = lambda d, poly=poly: zlib.crc32(d) & M if poly == 0xEDB88320 else _crc(d, poly)
    return out

def _crc(data, poly):
    crc = 0xFFFFFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (poly if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF

def murmur64a(data, seed=0):
    m = 0xc6a4a7935bd1e995; r = 47
    h = (seed ^ (len(data) * m)) & M64
    i = 0; n = len(data)
    while n - i >= 8:
        k = struct.unpack_from('<Q', data, i)[0]
        k = (k*m)&M64; k ^= k>>r; k = (k*m)&M64
        h ^= k; h = (h*m)&M64
        i += 8
    rem = data[i:]
    for j in range(len(rem)-1, -1, -1):
        h ^= rem[j] << (8*j)
    if rem: h = (h*m)&M64
    h ^= h>>r; h = (h*m)&M64; h ^= h>>r
    return h

def oaat(d):
    h = 0
    for c in d:
        h = (h + c) & M; h = (h + (h << 10)) & M; h ^= h >> 6
    h = (h + (h << 3)) & M; h ^= h >> 11; h = (h + (h << 15)) & M
    return h

def fnv1a32(d):
    h = 2166136261
    for c in d: h = ((h ^ c) * 16777619) & M
    return h

def murmur3_32(d, seed=0):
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

def sdbm(d):
    h = 0
    for c in d: h = (c + (h<<6) + (h<<16) - h) & M
    return h

def elf(d):
    h = 0
    for c in d:
        h = (h<<4) + c; g = h & 0xF0000000
        if g: h ^= g>>24
        h &= ~g & M
    return h

def js(d):
    h = 1315423911
    for c in d: h ^= ((h<<5) + c + (h>>2)) & M
    return h & M

def ap(d):
    h = 0xAAAAAAAA
    for i, c in enumerate(d):
        if i & 1: h ^= (~((h<<11) ^ c ^ (h>>5))) & M
        else: h ^= ((h<<7) ^ c * (h>>3)) & M
        h &= M
    return h

def bkdr(d, seed=131):
    h = 0
    for c in d: h = (h*seed + c) & M
    return h

def dek(d):
    h = len(d)
    for c in d: h = ((h<<5) ^ (h>>27) ^ c) & M
    return h

def pyhash(d):
    if not d: return 0
    x = (d[0] << 7) & M
    for c in d: x = ((1000003 * x) & M) ^ c
    x ^= len(d)
    return x

ALG32 = {'crc_std': lambda d: zlib.crc32(d) & M, 'crc_c': lambda d: _crc(d, 0x82F63B78),
 'crc_koop': lambda d: _crc(d, 0xEB31D82E), 'crc_0': lambda d: _crc(d, 0xEDB88320),
 'adler': lambda d: zlib.adler32(d) & M, 'fnv1a32': fnv1a32, 'murmur3': murmur3_32,
 'sdbm': sdbm, 'elf': elf, 'js': js, 'ap': ap, 'bkdr131': bkdr, 'bkdr1313': lambda d: bkdr(d,1313),
 'bkdr31': lambda d: bkdr(d,31), 'dek': dek, 'oaat': oaat, 'py': pyhash}
ALG64 = {'xxh64': xxh64, 'fnv1a64': fnv1a64, 'murmur64a': murmur64a}
TRANS = {'raw': lambda s: s, 'lower': lambda s: s.lower(), 'upper': lambda s: s.upper()}
ENCS = {'u8': lambda s: s.encode('utf-8'), 'u16': lambda s: s.encode('utf-16-le'),
        'u16be': lambda s: s.encode('utf-16-be')}

res = []
for an, af in ALG32.items():
    for tn, tf in TRANS.items():
        for en, ef in ENCS.items():
            ok = sum(1 for s, v in ALL if af(ef(tf(s))) == v)
            if ok: res.append((ok, an, tn, en, 'low'))
for an, af in ALG64.items():
    for tn, tf in TRANS.items():
        for en, ef in ENCS.items():
            for part in ('low', 'high'):
                def f(s, af=af, ef=ef, tf=tf, part=part):
                    h = af(ef(tf(s)))
                    return (h & M) if part == 'low' else (h >> 32)
                ok = sum(1 for s, v in ALL if f(s) == v)
                if ok: res.append((ok, an, tn, en, part))
res.sort(reverse=True)
print('hits:', res[:10] if res else 'NONE')
