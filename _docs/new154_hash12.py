# -*- coding: utf-8 -*-
import zlib, struct, hashlib
PAIRS = [('高模空单位', 0xE512D98D), ('美国', 390050034), ('菲律宾', 3972540324), ('莉莎', 287562419)]

def rotl(x,r): return ((x<<r)|(x>>(32-r)))&0xffffffff
def xxh32(data, seed=0):
    P1=2654435761;P2=2246822519;P3=3266489917;P4=668265263;P5=374761393
    n=len(data); i=0
    if n>=16:
        v1=(seed+P1+P2)&0xffffffff; v2=(seed+P2)&0xffffffff; v3=seed&0xffffffff; v4=(seed-P1)&0xffffffff
        while i<=n-16:
            def rnd(v,off):
                x=struct.unpack_from('<I',data,off)[0]
                v=(v+x*P2)&0xffffffff; v=rotl(v,13); return (v*P1)&0xffffffff
            v1=rnd(v1,i); v2=rnd(v2,i+4); v3=rnd(v3,i+8); v4=rnd(v4,i+12); i+=16
        h=(rotl(v1,1)+rotl(v2,7)+rotl(v3,12)+rotl(v4,18))&0xffffffff
    else: h=(seed+P5)&0xffffffff
    h=(h+n)&0xffffffff
    while i<=n-4:
        h=(h+struct.unpack_from('<I',data,i)[0]*P3)&0xffffffff; h=(rotl(h,17)*P4)&0xffffffff; i+=4
    while i<n:
        h=(h+data[i]*P5)&0xffffffff; h=(rotl(h,11)*P1)&0xffffffff; i+=1
    h^=h>>15; h=(h*P2)&0xffffffff; h^=h>>13; h=(h*P3)&0xffffffff; h^=h>>16
    return h
def fnv1a(b,seed=2166136261):
    h=seed
    for c in b: h=((h^c)*16777619)&0xffffffff
    return h
def djb2(b):
    h=5381
    for c in b: h=((h*33)+c)&0xffffffff
    return h
def djb2_0(b):
    h=0
    for c in b: h=((h*33)+c)&0xffffffff
    return h
def net_u16(s):
    b=s.encode('utf-16-le'); ch=[b[i]|(b[i+1]<<8) for i in range(0,len(b),2)]
    h1=(5381<<16)+5381; h2=h1; i=0; n=len(ch)
    while n>1:
        h1=((((h1<<5)+h1+(h1>>27))&0xffffffff)^ch[i])&0xffffffff
        h2=((((h2<<5)+h2+(h2>>27))&0xffffffff)^ch[i+1])&0xffffffff
        i+=2; n-=2
    if n>0: h1=((((h1<<5)+h1+(h1>>27))&0xffffffff)^ch[i])&0xffffffff
    return (h1+h2*1566083941)&0xffffffff
def sdbm(b):
    h=0
    for c in b: h=(c+(h<<6)+(h<<16)-h)&0xffffffff
    return h
def java(b):
    h=0
    for c in b: h=(31*h+c)&0xffffffff
    return h
def jenkins(b):
    h=0
    for c in b:
        h=(h+c)&0xffffffff; h=(h+(h<<10))&0xffffffff; h^=h>>6
    h=(h+(h<<3))&0xffffffff; h^=h>>11; h=(h+(h<<15))&0xffffffff
    return h&0xffffffff
def elf(b):
    h=0
    for c in b:
        h=(h<<4)+c; g=h&0xf0000000
        if g: h^=g>>24
        h&=~g
    return h&0xffffffff

algos={'crc32':lambda b: zlib.crc32(b)&0xffffffff,'adler':lambda b: zlib.adler32(b)&0xffffffff,
       'fnv1a':fnv1a,'djb2':djb2,'djb2_0':djb2_0,'sdbm':sdbm,'java':java,'jenkins':jenkins,
       'elf':elf,'xxh32':xxh32,'md5_lo':lambda b: struct.unpack('<I',hashlib.md5(b).digest()[:4])[0],
       'sha1_lo':lambda b: struct.unpack('<I',hashlib.sha1(b).digest()[:4])[0],
       'md5_hi':lambda b: struct.unpack('<I',hashlib.md5(b).digest()[-4:])[0]}

for val, target in PAIRS:
    hits=[]
    for enc in ('utf-8','utf-16-le','utf-16-be','gbk'):
        try: b = val.encode(enc)
        except Exception: continue
        for n,f in algos.items():
            if f(b)==target: hits.append((n,enc))
    if net_u16(val)==target: hits.append(('net_u16','utf-16'))
    print(repr(val), hex(target), 'HITS', hits)
