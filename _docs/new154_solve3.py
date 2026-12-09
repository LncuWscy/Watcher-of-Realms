# -*- coding: utf-8 -*-
import zlib, struct, itertools
A = {'4010': 1853646361, '4011': 1853646362, '1000': 3843217805, '4006': 287562422}

def rotl(x,r): return ((x<<r)|(x>>(32-r)))&0xffffffff
def murmur3(data, seed=0):
    c1=0xcc9e2d51; c2=0x1b873593; h=seed; L=len(data); nb=L//4
    for i in range(nb):
        k=struct.unpack_from('<I',data,i*4)[0]
        k=(k*c1)&0xffffffff; k=rotl(k,15); k=(k*c2)&0xffffffff
        h^=k; h=rotl(h,13); h=(h*5+0xe6546b64)&0xffffffff
    tail=data[nb*4:]; k=0
    if len(tail)>=3: k^=tail[2]<<16
    if len(tail)>=2: k^=tail[1]<<8
    if len(tail)>=1:
        k^=tail[0]; k=(k*c1)&0xffffffff; k=rotl(k,15); k=(k*c2)&0xffffffff; h^=k
    h^=L; h^=h>>16; h=(h*0x85ebca6b)&0xffffffff; h^=h>>13; h=(h*0xc2b2ae35)&0xffffffff; h^=h>>16
    return h
def fnv1a(b):
    h=2166136261
    for c in b: h=((h^c)*16777619)&0xffffffff
    return h
def djb2(b):
    h=5381
    for c in b: h=((h*33)+c)&0xffffffff
    return h
def bkdr(b,seed=131):
    h=0
    for c in b: h=(h*seed+c)&0xffffffff
    return h
def sdbm(b):
    h=0
    for c in b: h=(c+(h<<6)+(h<<16)-h)&0xffffffff
    return h
def elf(b):
    h=0
    for c in b:
        h=(h<<4)+c; g=h&0xf0000000
        if g: h^=g>>24
        h&=~g&0xffffffff
    return h&0xffffffff
def java(b):
    h=0
    for c in b: h=(31*h+c)&0xffffffff
    return h
ALG = {'crc32':lambda b: zlib.crc32(b)&0xffffffff,'adler':lambda b: zlib.adler32(b)&0xffffffff,
       'fnv1a':fnv1a,'djb2':djb2,'bkdr131':lambda b:bkdr(b,131),'bkdr1313':lambda b:bkdr(b,1313),
       'sdbm':sdbm,'elf':elf,'java':java,'murmur3':murmur3}
def net_u16(s):
    b=s.encode('utf-16-le'); ch=[b[i]|(b[i+1]<<8) for i in range(0,len(b),2)]
    h1=(5381<<16)+5381; h2=h1; i=0; n=len(ch)
    while n>1:
        h1=((((h1<<5)+h1+(h1>>27))&0xffffffff)^ch[i])&0xffffffff
        h2=((((h2<<5)+h2+(h2>>27))&0xffffffff)^ch[i+1])&0xffffffff
        i+=2; n-=2
    if n>0: h1=((((h1<<5)+h1+(h1>>27))&0xffffffff)^ch[i])&0xffffffff
    return (h1+h2*1566083941)&0xffffffff
ALG['net_u16']=net_u16

tables=['Unit','unit','CData_Unit','Unit_Element','unit_element','CDataUnit','UnitData','UNIT']
fields=['m_mName','mName','m_name','Name','name','m_mHeroName','HeroName','m_Name','m_UnitName','m_mUnitName']
seps=['_','.',':','|','/','#','-','','::','$']
prefixes=['','muf_','Lang_','lang_','LANG_']
suffixes=['','_cn','_CN','_zh','_hans']

count=0; hits=[]
for t in tables:
    for f in fields:
        for s1 in seps:
            for s2 in seps:
                for pre in prefixes:
                    for suf in suffixes:
                        for form in (0,1,2,3,4):
                            def mk(i, t=t,f=f,s1=s1,s2=s2,pre=pre,suf=suf,form=form):
                                if form==0: base='%s%s%s%s%s%s'%(pre,t,s1,f,s2,i)
                                elif form==1: base='%s%s%s%s%s%s'%(pre,f,s1,t,s2,i)
                                elif form==2: base='%s%s%s%s%s%s'%(pre,t,s1,i,s2,f)
                                elif form==3: base='%s%s%s%s%s%s'%(pre,f,s1,i,s2,t)
                                else: base='%s%s%s%s%s'%(pre,t,s1,f,s2)  # no id
                                return base+suf
                            count+=1
                            v=mk('4010')
                            for an,fn in ALG.items():
                                try: hh=fn(v) if an=='net_u16' else fn(v.encode())
                                except Exception: continue
                                if hh==A['4010']:
                                    # verify on others
                                    ok=all((fn(mk(i)) if an=='net_u16' else fn(mk(i).encode()))==tgt for i,tgt in A.items())
                                    if ok: hits.append((t,f,s1,s2,pre,suf,form,an))
print('combos', count, 'hits', hits[:10], 'total', len(hits))
