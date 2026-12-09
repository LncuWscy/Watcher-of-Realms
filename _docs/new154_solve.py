# -*- coding: utf-8 -*-
def u16(s):
    b=s.encode('utf-16-le'); return [b[i]|(b[i+1]<<8) for i in range(0,len(b),2)]
def net(s):
    ch=u16(s); h1=(5381<<16)+5381; h2=h1; i=0; n=len(ch)
    while n>1:
        h1=((((h1<<5)+h1+(h1>>27))&0xffffffff)^ch[i])&0xffffffff
        h2=((((h2<<5)+h2+(h2>>27))&0xffffffff)^ch[i+1])&0xffffffff
        i+=2; n-=2
    if n>0: h1=((((h1<<5)+h1+(h1>>27))&0xffffffff)^ch[i])&0xffffffff
    return (h1+h2*1566083941)&0xffffffff

TARGETS = {'4010': 1853646361, '4008': 287562412, '1000': 3843217805, '2377': None}
# find template for 4010 and validate on 4008 and 1000
import itertools
tables=['Unit','unit','CData_Unit','Unit_Element','UnitElement','unit_element']
fields=['m_mName','mName','m_name','name','m_mHeroName','HeroName','m_Name']
seps=['_','.',':','|','/','#','-','','::']
pads=[lambda i:i, lambda i:'0'+i, lambda i:'%05d'%int(i)]

found=[]
for t in tables:
    for f in fields:
        for s1 in seps:
            for s2 in seps:
                for pname,pad in [('raw',pads[0]),('pad5',pads[2])]:
                    for form in (0,1,2,3):
                        if form==0: mk=lambda i: t+s1+f+s2+pad(i)
                        elif form==1: mk=lambda i: f+s1+t+s2+pad(i)
                        elif form==2: mk=lambda i: t+s1+pad(i)+s2+f
                        else: mk=lambda i: f+s1+pad(i)
                        k4010=net(mk('4010'))
                        if k4010==1853646361:
                            found.append((t,f,s1,s2,pname,form, net(mk('4008'))==287562412, net(mk('1000'))==3843217805))
print('found', found[:10])
print('count', len(found))
