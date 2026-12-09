# -*- coding: utf-8 -*-
import zlib, struct
def fnv1a(s):
    h=0x811c9dc5
    for ch in s.encode('utf-8'):
        h^=ch; h=(h*0x01000193)&0xffffffff
    return h
def fnv1(s):
    h=0x811c9dc5
    for ch in s.encode('utf-8'):
        h=(h*0x01000193)&0xffffffff; h^=ch
    return h
def djb2(s):
    h=5381
    for ch in s.encode('utf-8'): h=((h*33)+ch)&0xffffffff
    return h
def djb2x(s):
    h=5381
    for ch in s.encode('utf-8'): h=((h*33)^ch)&0xffffffff
    return h
def sdbm(s):
    h=0
    for ch in s.encode('utf-8'): h=(ch+(h<<6)+(h<<16)-h)&0xffffffff
    return h
def murmur3_32(data, seed=0):
    c1=0xcc9e2d51; c2=0x1b873593; h=seed
    length=len(data); nblocks=length//4
    for i in range(nblocks):
        k=struct.unpack_from('<I',data,i*4)[0]
        k=(k*c1)&0xffffffff; k=((k<<15)|(k>>17))&0xffffffff; k=(k*c2)&0xffffffff
        h^=k; h=((h<<13)|(h>>19))&0xffffffff; h=(h*5+0xe6546b64)&0xffffffff
    tail=data[nblocks*4:]; k=0
    if len(tail)>=3: k^=tail[2]<<16
    if len(tail)>=2: k^=tail[1]<<8
    if len(tail)>=1:
        k^=tail[0]; k=(k*c1)&0xffffffff; k=((k<<15)|(k>>17))&0xffffffff; k=(k*c2)&0xffffffff; h^=k
    h^=length; h^=h>>16; h=(h*0x85ebca6b)&0xffffffff; h^=h>>13; h=(h*0xc2b2ae35)&0xffffffff; h^=h>>16
    return h

s='高模空单位'
print('target', 3843217805, hex(3843217805))
for name,f in [('crc32',lambda x: zlib.crc32(x.encode())&0xffffffff),('fnv1a',fnv1a),('fnv1',fnv1),('djb2',djb2),('djb2x',djb2x),('sdbm',sdbm),('murmur3',lambda x: murmur3_32(x.encode())),('java',lambda x: __import__('functools').reduce(lambda h,c:(31*h+ord(c))&0xffffffff, x, 0))]:
    print(name, f(s))
print('--- value-only vs key-name tests for 洛克什 ---')
for v in ('洛克什',):
    for name,f in [('crc32',lambda x: zlib.crc32(x.encode())&0xffffffff),('fnv1a',fnv1a),('murmur3',lambda x: murmur3_32(x.encode()))]:
        print(name, f(v))
