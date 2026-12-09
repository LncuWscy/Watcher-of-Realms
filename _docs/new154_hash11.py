# -*- coding: utf-8 -*-
import hashlib, struct, zlib, itertools
TARGET = 3843217805
ID='1000'
tmpls=set()
for sep in ['_','.',':','|','/','#','-','']:
    for t in ('Unit','unit','UNIT'):
        tmpls.add('%s%sm_mName%s%s'%(t,sep,sep,ID))
        tmpls.add('%s%sm_mName'%(t,sep))
        tmpls.add('m_mName%s%s'%(sep,ID))
        tmpls.add('%s%s%s'%(t,sep,ID))
tmpls |= {'Unit_m_mName_1000','Unit_mName_1000','m_mName_1000','1000'}

def djb2_0(s, enc='utf-8'):
    h=0
    for c in s.encode(enc): h=((h*33)+c)&0xffffffff
    return h
def djb2_0_u16(s):
    h=0
    for c in s.encode('utf-16-le'): h=((h*33)+c)&0xffffffff
    return h
def fnv1a64(s):
    h=0xcbf29ce484222325
    for c in s.encode(): h=((h^c)*0x100000001b3)&0xffffffffffffffff
    return h
def fnv1_64(s):
    h=0xcbf29ce484222325
    for c in s.encode(): h=((h*0x100000001b3)&0xffffffffffffffff)^c
    return h
def murmur2(data, seed=0):
    m=0x5bd1e995; r=24; h=(seed^len(data))&0xffffffff; i=0; n=len(data)
    while n-i>=4:
        k=struct.unpack_from('<I',data,i)[0]
        k=(k*m)&0xffffffff; k^=k>>r; k=(k*m)&0xffffffff
        h=(h*m)&0xffffffff; h^=k; i+=4
    rem=data[i:]
    if len(rem)==3: h^=rem[2]<<16
    if len(rem)>=2: h^=rem[1]<<8
    if len(rem)>=1: h^=rem[0]; h=(h*m)&0xffffffff
    h^=h>>13; h=(h*m)&0xffffffff; h^=h>>15
    return h

hits=[]
for s in sorted(tmpls):
    for algo in ('md5','sha1','sha256'):
        d=getattr(hashlib,algo)(s.encode()).digest()
        for off in (0,):
            for endian in ('<','>'):
                if struct.unpack(endian+'I', d[off:off+4])[0]==TARGET: hits.append((s,algo,endian))
    for nm,f in [('djb2_0',djb2_0),('djb2_0_u16',djb2_0_u16),('fnv1a64lo',lambda x: fnv1a64(x)&0xffffffff),
                 ('fnv1a64hi',lambda x: fnv1a64(x)>>32),('fnv1_64lo',lambda x: fnv1_64(x)&0xffffffff),
                 ('fnv1_64hi',lambda x: fnv1_64(x)>>32),('murmur2',lambda x: murmur2(x.encode()))]:
        if f(s)==TARGET: hits.append((s,nm))
print('hits', hits)
print('djb2_0(Unit_m_mName_1000)', hex(djb2_0('Unit_m_mName_1000')))
print('target', hex(TARGET))
