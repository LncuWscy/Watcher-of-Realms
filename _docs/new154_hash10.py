# -*- coding: utf-8 -*-
import zlib, struct, hashlib
TARGET = 3843217805
VALUE = '高模空单位'
KEYS = ['Unit_m_mName_1000','Unit_mName_1000','unit_m_mname_1000','Unit_m_mName_1000',
        'm_mName_1000','1000','Unit_1000','Unit_m_mName']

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
def fnv1a(b, seed=2166136261):
    h=seed
    for c in b: h=((h^c)*16777619)&0xffffffff
    return h
def djb2(b):
    h=5381
    for c in b: h=((h*33)+c)&0xffffffff
    return h
def netstr_u16(s):
    b=s.encode('utf-16-le'); ch=[b[i]|(b[i+1]<<8) for i in range(0,len(b),2)]
    h1=(5381<<16)+5381; h2=h1; i=0; n=len(ch)
    while n>1:
        h1=((((h1<<5)+h1+(h1>>27))&0xffffffff)^ch[i])&0xffffffff
        h2=((((h2<<5)+h2+(h2>>27))&0xffffffff)^ch[i+1])&0xffffffff
        i+=2; n-=2
    if n>0: h1=((((h1<<5)+h1+(h1>>27))&0xffffffff)^ch[i])&0xffffffff
    return (h1+h2*1566083941)&0xffffffff

def hashes(s):
    out={}
    for tag,b in (('u8',s.encode('utf-8')),('u16',s.encode('utf-16-le'))):
        out['crc32_'+tag]=zlib.crc32(b)&0xffffffff
        out['fnv1a_'+tag]=fnv1a(b)
        out['djb2_'+tag]=djb2(b)
        out['xxh32_'+tag]=xxh32(b)
    out['net_u16']=netstr_u16(s)
    return out

cands = KEYS + [VALUE, '高模空单位']
for s in cands:
    for n,v in hashes(s).items():
        if v==TARGET: print('HIT', repr(s), n)
print('done')
print('crc32 of value utf8', hex(zlib.crc32(VALUE.encode())&0xffffffff))
print('md5 first4', hashlib.md5(VALUE.encode()).hexdigest()[:8])
