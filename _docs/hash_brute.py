
# -*- coding: utf-8 -*-
import zlib, struct, itertools, hashlib, functools

TARGETS = {
 1152835713: ("2369","236907"),
 1152835714: ("2369","236907"),
 1152835715: ("2369","236907"),
}
want = 1152835713

def rotl(x,r): return ((x<<r)|(x>>(32-r)))&0xFFFFFFFF
def murmur3(data, seed=0):
    c1=0xcc9e2d51; c2=0x1b873593; h=seed; L=len(data); nb=L//4
    for i in range(nb):
        k=struct.unpack_from('<I',data,i*4)[0]
        k=(k*c1)&0xFFFFFFFF; k=rotl(k,15); k=(k*c2)&0xFFFFFFFF
        h^=k; h=rotl(h,13); h=(h*5+0xe6546b64)&0xFFFFFFFF
    tail=data[nb*4:]; k=0
    if len(tail)>=3: k^=tail[2]<<16
    if len(tail)>=2: k^=tail[1]<<8
    if len(tail)>=1:
        k^=tail[0]; k=(k*c1)&0xFFFFFFFF; k=rotl(k,15); k=(k*c2)&0xFFFFFFFF; h^=k
    h^=L; h^=h>>16; h=(h*0x85ebca6b)&0xFFFFFFFF; h^=h>>13; h=(h*0xc2b2ae35)&0xFFFFFFFF; h^=h>>16
    return h
def fnv1a(b):
    h=2166136261
    for c in b: h=((h^c)*16777619)&0xFFFFFFFF
    return h
def fnv1(b):
    h=2166136261
    for c in b: h=((h*16777619)&0xFFFFFFFF)^c
    return h
def djb2(b):
    h=5381
    for c in b: h=(h*33+c)&0xFFFFFFFF
    return h
def djb2x(b):
    h=5381
    for c in b: h=((h*33)^c)&0xFFFFFFFF
    return h
def sdbm(b):
    h=0
    for c in b: h=(c+(h<<6)+(h<<16)-h)&0xFFFFFFFF
    return h
def bkdr(b,seed=131):
    h=0
    for c in b: h=(h*seed+c)&0xFFFFFFFF
    return h
def js(b):
    h=1315423911
    for c in b: h^=((h<<5)+c+(h>>2))&0xFFFFFFFF
    return h&0xFFFFFFFF
def elf(b):
    h=0
    for c in b:
        h=(h<<4)+c; g=h&0xF0000000
        if g: h^=g>>24
        h&=~g&0xFFFFFFFF
    return h&0xFFFFFFFF
def mono(b):
    h=0
    for c in b: h=(31*h+c)&0xFFFFFFFF
    return h
ALGOS = {
 'crc32': lambda b: zlib.crc32(b)&0xFFFFFFFF,
 'adler': lambda b: zlib.adler32(b)&0xFFFFFFFF,
 'fnv1a': fnv1a, 'fnv1': fnv1,
 'djb2': djb2, 'djb2x': djb2x, 'sdbm': sdbm,
 'bkdr131': lambda b: bkdr(b,131), 'bkdr1313': lambda b: bkdr(b,1313), 'bkdr33': lambda b: bkdr(b,33),
 'js': js, 'elf': elf, 'mono': mono,
 'murmur0': lambda b: murmur3(b,0),
 'md5lo': lambda b: struct.unpack('<I', hashlib.md5(b).digest()[:4])[0],
 'sha1lo': lambda b: struct.unpack('<I', hashlib.sha1(b).digest()[:4])[0],
 'sha256lo': lambda b: struct.unpack('<I', hashlib.sha256(b).digest()[:4])[0],
}
prefixes = ['', 'Skill', 'skill', 'CData_Skill', 'CData.Skill', 'Table_Skill', 'Skill_']
fields = ['m_mSkillName', 'm_mSkillDesc', 'SkillName', 'name', 'm_mSkillSimpleDesc']
seps = ['_', '.', ':', '|', '/', '']
ids = ['236907', '2369', 'skill_236907', '23690701']
levels = ['', '1', '2', '3', '4', '5']
tpl = []
for p in prefixes:
  for f in fields:
    for s in seps:
      for i in ids:
        for l in levels:
          for s2 in seps:
            cand = []
            if p: cand.append(p+s)
            cand.append(f+s+i+ (s2+l if l else ''))
            tpl.append(''.join(cand))
tpl = list(dict.fromkeys(tpl))
print("templates", len(tpl))
hits=[]
for t in tpl:
    b=t.encode()
    for an,fn in ALGOS.items():
        if fn(b)==want: hits.append((t,an))
print("hits", hits[:20])
