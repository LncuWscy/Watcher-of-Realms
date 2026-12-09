# -*- coding: utf-8 -*-
import zlib, struct
def fnv1a(s):
    h=0x811c9dc5
    for ch in s.encode(): h^=ch; h=(h*0x01000193)&0xffffffff
    return h
def fnv1(s):
    h=0x811c9dc5
    for ch in s.encode(): h=(h*0x01000193)&0xffffffff; h^=ch
    return h
def djb2(s):
    h=5381
    for ch in s.encode(): h=((h*33)+ch)&0xffffffff
    return h
def murmur3_32(data, seed=0):
    c1=0xcc9e2d51; c2=0x1b873593; h=seed; length=len(data); nb=length//4
    for i in range(nb):
        k=struct.unpack_from('<I',data,i*4)[0]
        k=(k*c1)&0xffffffff; k=((k<<15)|(k>>17))&0xffffffff; k=(k*c2)&0xffffffff
        h^=k; h=((h<<13)|(h>>19))&0xffffffff; h=(h*5+0xe6546b64)&0xffffffff
    tail=data[nb*4:]; k=0
    if len(tail)>=3: k^=tail[2]<<16
    if len(tail)>=2: k^=tail[1]<<8
    if len(tail)>=1:
        k^=tail[0]; k=(k*c1)&0xffffffff; k=((k<<15)|(k>>17))&0xffffffff; k=(k*c2)&0xffffffff; h^=k
    h^=length; h^=h>>16; h=(h*0x85ebca6b)&0xffffffff; h^=h>>13; h=(h*0xc2b2ae35)&0xffffffff; h^=h>>16
    return h
def xxh32(data, seed=0):
    P1=2654435761;P2=2246822519;P3=3266489917;P4=668265263;P5=374761393
    n=len(data); i=0
    if n>=16:
        v1=(seed+P1+P2)&0xffffffff; v2=(seed+P2)&0xffffffff; v3=seed&0xffffffff; v4=(seed-P1)&0xffffffff
        while i<=n-16:
            for vi in range(4):
                pass
            def rnd(v,off):
                x=struct.unpack_from('<I',data,off)[0]
                v=(v+x*P2)&0xffffffff; v=((v<<13)|(v>>19))&0xffffffff; return (v*P1)&0xffffffff
            v1=rnd(v1,i); v2=rnd(v2,i+4); v3=rnd(v3,i+8); v4=rnd(v4,i+12); i+=16
        h=(v1<<1|v1>>31)+(v2<<7|v2>>25)+(v3<<12|v3>>20)+(v4<<18|v4>>14)
        h&=0xffffffff
    else:
        h=(seed+P5)&0xffffffff
    h=(h+n)&0xffffffff
    while i<=n-4:
        h=(h+struct.unpack_from('<I',data,i)[0]*P3)&0xffffffff
        h=(((h<<17)|(h>>15))*P4)&0xffffffff; i+=4
    while i<n:
        h=(h+data[i]*P5)&0xffffffff; h=(((h<<11)|(h>>21))*P1)&0xffffffff; i+=1
    h^=h>>15; h=(h*P2)&0xffffffff; h^=h>>13; h=(h*P3)&0xffffffff; h^=h>>16
    return h

targets={'Unit_m_mName_1000':3843217805,'Unit_m_mName_2377':None,'洛克什':3298770685}
for s,t in targets.items():
    print(s, 'target', t)
    print('  crc32', zlib.crc32(s.encode())&0xffffffff, 'crc32_utf16', zlib.crc32(s.encode('utf-16-le'))&0xffffffff)
    print('  fnv1a', fnv1a(s), 'fnv1', fnv1(s), 'djb2', djb2(s))
    print('  murmur3', murmur3_32(s.encode()), 'xxh32', xxh32(s.encode()))
    print('  crc32 lower', zlib.crc32(s.lower().encode())&0xffffffff)
