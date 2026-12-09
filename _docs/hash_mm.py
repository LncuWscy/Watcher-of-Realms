
# -*- coding: utf-8 -*-
import zlib, struct, hashlib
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
def netfx(d):
    chars=[d[i]|(d[i+1]<<8) for i in range(0,len(d)-1,2)]
    h1=5381; h2=5381
    i=0; L=len(chars)
    while L>2:
        h1=(((h1<<5)+h1)^chars[i])&M
        h2=(((h2<<5)+h2)^chars[i+1])&M
        i+=2; L-=2
    if L>0: h1=(((h1<<5)+h1)^chars[i])&M
    return (h1 + h2*1566083941)&M
ALGOS = {'crc32': lambda d: zlib.crc32(d)&M, 'adler': lambda d: zlib.adler32(d)&M,
 'fnv1a': fnv1a, 'djb2': djb2, 'djb2x': djb2x, 'sdbm': sdbm, 'elf': elf, 'js': js,
 'murmur3': murmur3, 'mono': mono, 'netfx': netfx,
 'djb2_0': lambda d: djb2(d,0), 'djb2x_0': lambda d: djb2x(d,0),
 'md5lo': lambda d: struct.unpack('<I', hashlib.md5(d).digest()[:4])[0],
 'sha1lo': lambda d: struct.unpack('<I', hashlib.sha1(d).digest()[:4])[0]}
ENCS = {'u8': lambda s: s.encode('utf-8'), 'u16le': lambda s: s.encode('utf-16-le')}
def transforms(s):
    t, rest = s.split('_',1)
    out = {'as-is': s}
    # rest = "mBuffName_234899_3" -> insert m_ -> "m_mBuffName_..."
    out['m_m'] = t + '_m_' + rest
    out['drop-m'] = t + '_' + rest[2:] if rest.startswith('m') and not rest.startswith('m_') else s
    out['lower'] = s.lower()
    out['no-suffix'] = '_'.join(s.split('_')[:-1])
    out['table-rest'] = rest
    return out
tn = list(transforms(P[0][0]).keys())
hits=[]
for v in tn:
    for an,fn in ALGOS.items():
        for en,ef in ENCS.items():
            ok = sum(1 for s,k in P if fn(ef(transforms(s)[v]))==k)
            if ok: hits.append((ok,v,an,en))
print(hits[:10] if hits else "none")
print("sample m_m transform:", transforms(P[0][0])['m_m'])
