# -*- coding: utf-8 -*-
def u16(s):
    b=s.encode('utf-16-le'); return [b[i]|(b[i+1]<<8) for i in range(0,len(b),2)]
def mono_hash(s, init=0):
    h=init
    for c in u16(s): h=((h<<5)-h+c)&0xffffffff   # h*31 + c
    return h
def mono_hash_signed(s):
    h=0
    for c in u16(s):
        h=((h<<5)-h+c)&0xffffffff
    return h-0x100000000 if h>=0x80000000 else h

tests = {
 'Unit_m_mName_4010': 1853646361,
 'Unit_m_mName_4011': 1853646362,
 'Unit_m_mName_1000': 3843217805,
}
for s,t in tests.items():
    print(s, hex(mono_hash(s)), 'target', hex(t), 'MATCH' if mono_hash(s)==t else '')
