
# -*- coding: utf-8 -*-
import zlib, struct, hashlib
M=0xFFFFFFFF
# 已知：CN 池里 2369 的名字 = 瑟芮妮缇，其键 3680040068；2439 迦洛克 = 3538877572
PAIRS = [
 ('Unit_m_mName_2369', 3680040068),
 ('Unit_m_mName_2439', 3538877572),
 ('Unit_m_mName_2377', 3298770685),
 ('Unit_m_mName_2380', 213656965),
 ('Unit_m_mName_2422', 564458090),
 ('Unit_m_mHeroDesignation_2369', 854600818),   # 白银之歌游骑
]
def rotl(x,r): return ((x<<r)|(x>>(32-r)))&M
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
def elf(d):
    h=0
    for c in d:
        h=(h<<4)+c; g=h&0xF0000000
        if g: h^=g>>24
        h&=~g&M
    return h
def js(d):
    h=1315423911
    for c in d: h^=((h<<5)+c+(h>>2))&M
    return h&M
def mono(d):
    h=0
    for c in d: h=(31*h+c)&M
    return h
ALGOS = {'crc32': lambda d: zlib.crc32(d)&M, 'adler': lambda d: zlib.adler32(d)&M,
 'fnv1a': fnv1a, 'fnv1': fnv1, 'djb2': djb2, 'djb2x': djb2x, 'sdbm': sdbm, 'elf': elf,
 'js': js, 'murmur3': murmur3, 'mono': mono,
 'djb2_0': lambda d: djb2(d,0), 'djb2x_0': lambda d: djb2x(d,0),
 'md5lo': lambda d: struct.unpack('<I', hashlib.md5(d).digest()[:4])[0],
 'sha1lo': lambda d: struct.unpack('<I', hashlib.sha1(d).digest()[:4])[0],
 'sha256lo': lambda d: struct.unpack('<I', hashlib.sha256(d).digest()[:4])[0]}
ENCS = {'u8': lambda s: s.encode('utf-8'), 'u16le': lambda s: s.encode('utf-16-le')}
for an,fn in ALGOS.items():
    for en,ef in ENCS.items():
        ok = sum(1 for s,v in PAIRS if fn(ef(s))==v)
        if ok: print("HIT", an, en, ok, "/", len(PAIRS))
print("baseline sample:", {an: fn(ENCS['u8'](PAIRS[0][0])) for an,fn in list(ALGOS.items())[:5]}, "want", PAIRS[0][1])
