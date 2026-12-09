# -*- coding: utf-8 -*-
import struct, zlib, itertools
T = {'4010': 1853646361, '4008': 287562412, '1000': 3843217805, '4006': 287562422}

def fnv1a(b):
    h=2166136261
    for c in b: h=((h^c)*16777619)&0xffffffff
    return h
def fnv1(b):
    h=2166136261
    for c in b: h=((h*16777619)&0xffffffff)^c
    return h
def djb2(b):
    h=5381
    for c in b: h=((h*33)+c)&0xffffffff
    return h
def djb2_0(b):
    h=0
    for c in b: h=((h*33)+c)&0xffffffff
    return h
def crc(b): return zlib.crc32(b)&0xffffffff

bases = ['Unit_m_mName_','Unit.m_mName.','Unit_m_mName','m_mName_','m_mName','Unit_mName_','Unit','']
algos = {'crc32':crc,'fnv1a':fnv1a,'fnv1':fnv1,'djb2':djb2,'djb2_0':djb2_0}
hits=[]
for base in bases:
    for enc in ('u8','u16'):
        for packfmt in ('<i','<I','>i','<q','<h'):
            for order in (0,1):
                def mk(i):
                    idb = struct.pack(packfmt, int(i))
                    s = base.encode('utf-16-le') if enc=='u16' else base.encode()
                    return (s+idb) if order==0 else (idb+s)
                ok = all(any(f(mk(i))==t for f in algos.values()) for i,t in T.items())
                if ok:
                    hits.append((base,enc,packfmt,order))
print('hits', hits)
# print sample values for the most likely
for base in ['Unit_m_mName_','m_mName']:
    for packfmt in ('<i','<I'):
        b = base.encode()+struct.pack(packfmt,4010)
        print(base, packfmt, hex(crc(b)), hex(fnv1a(b)), hex(djb2(b)), 'want', hex(1853646361))
