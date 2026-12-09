# -*- coding: utf-8 -*-
import zlib, struct
TARGET = 3843217805
UID = 1000
def u16(s):
    b=s.encode('utf-16-le'); return [b[i]|(b[i+1]<<8) for i in range(0,len(b),2)]
def fnv1a_chars(s, seed=2166136261, prime=16777619):
    h=seed
    for c in u16(s): h=((h^c)*prime)&0xffffffff
    return h
def fnv1a_bytes(s, seed=2166136261, prime=16777619):
    h=seed
    for c in s.encode('utf-8'): h=((h^c)*prime)&0xffffffff
    return h
def crc32c(b):
    crc=0xffffffff
    for c in b:
        crc^=c
        for _ in range(8): crc=(crc>>1)^(0x82F63B78 if crc&1 else 0)
    return crc^0xffffffff
def xxh32(data, seed=0):
    P1=2654435761;P2=2246822519;P3=3266489917;P4=668265263;P5=374761393
    def rotl(x,r): return ((x<<r)|(x>>(32-r)))&0xffffffff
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
def jenkins(b):
    h=0
    for c in b:
        h=(h+c)&0xffffffff; h=(h+(h<<10))&0xffffffff; h^=h>>6
    h=(h+(h<<3))&0xffffffff; h^=h>>11; h=(h+(h<<15))&0xffffffff
    return h&0xffffffff

tmpls=set()
for sep in ['_','.',':','|','/','#','-','']:
    tmpls.add('Unit%sm_mName%s%s'%(sep,sep,UID))
    tmpls.add('Unit%s%s%sm_mName'%(sep,UID,sep))
    tmpls.add('m_mName%s%s'%(sep,UID))
    tmpls.add('Unit%s%s'%(sep,UID))
tmpls.add('Unit_m_mName_%s'%UID); tmpls.add('unit_m_mname_%s'%UID)
tmpls.add('Unit_m_mName_%s '%UID)

algos = {'fnv1a_chars':fnv1a_chars,'fnv1a_bytes':fnv1a_bytes,
         'crc32':lambda s: zlib.crc32(s.encode())&0xffffffff,
         'crc32c':lambda s: crc32c(s.encode()),
         'xxh32':lambda s: xxh32(s.encode()),
         'xxh32_u16':lambda s: xxh32(s.encode('utf-16-le')),
         'jenkins':lambda s: jenkins(s.encode()),
         'jenkins_u16':lambda s: jenkins(s.encode('utf-16-le'))}
hits=[]
for t in sorted(tmpls):
    for an,f in algos.items():
        try: v=f(t)
        except Exception: continue
        if v==TARGET: hits.append((t,an))
print('hits', hits)
print('samples Unit_m_mName_1000:')
for an,f in algos.items(): print('  ',an,hex(f('Unit_m_mName_1000')))
