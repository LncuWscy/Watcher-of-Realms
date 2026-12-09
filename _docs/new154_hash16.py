# -*- coding: utf-8 -*-
import os, sys, struct, zlib
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def grab(bundle):
    env = UnityPy.load(bundle)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d=o.read(); sc=getattr(d,'m_Script',None)
        return str(getattr(d,'m_Name','') or ''), (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    return None,None
def langkeys(path):
    nm,b = grab(path)
    pool,q = delim.read_pool(b,17)
    A,B,C = struct.unpack_from('<III', b, q+1)
    dbs,ec = struct.unpack_from('<II', b, C)
    per = dbs//ec
    return set(struct.unpack_from('<II', b, C+8+per*i)[0] for i in range(ec))
keys = langkeys(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
ui = delim.parse_table(open(r'D:\Yx\WOR\_docs\new154\muf\UILanguage.bytes','rb').read(), name='UILanguage', decode=False)
names = [e['key'][0] for e in ui['dict']]

def rs(b):
    a=63689; bb=378551; h=0
    for c in b: h=(h*a+c)&0xffffffff; a=(a*bb)&0xffffffff
    return h
def js(b):
    h=1315423911
    for c in b: h^=((h<<5)+c+(h>>2))&0xffffffff
    return h&0xffffffff
def pjw(b):
    h=0
    for c in b:
        h=(h<<4)+c; g=h&0xf0000000
        if g: h^=g>>24
        h&=~g&0xffffffff
    return h&0xffffffff
def elf(b):
    h=0
    for c in b:
        h=(h<<4)+c; g=h&0xf0000000
        if g: h^=g>>24
        h&=~g&0xffffffff
    return h&0xffffffff
def bkdr(b, seed=131):
    h=0
    for c in b: h=(h*seed+c)&0xffffffff
    return h
def sdbm(b):
    h=0
    for c in b: h=(c+(h<<6)+(h<<16)-h)&0xffffffff
    return h
def dek(b):
    h=len(b)
    for c in b: h=((h<<5)^(h>>27)^c)&0xffffffff
    return h
def ap(b):
    h=0xAAAAAAAA
    for i,c in enumerate(b):
        if i&1: h^=(~((h<<11)^c^(h>>5)))&0xffffffff
        else: h^=((h<<7)^c*(h>>3))&0xffffffff
    return h&0xffffffff
def fnv1a(b,seed=2166136261):
    h=seed
    for c in b: h=((h^c)*16777619)&0xffffffff
    return h
def fnv1a_alt(b,seed=2166136261):
    h=seed
    for c in b: h=((h*16777619)&0xffffffff)^c
    return h
def crc(b): return zlib.crc32(b)&0xffffffff
def adler(b): return zlib.adler32(b)&0xffffffff

algos = {'rs':rs,'js':js,'pjw':pjw,'elf':elf,'bkdr131':lambda b: bkdr(b,131),'bkdr1313':lambda b: bkdr(b,1313),
         'sdbm':sdbm,'dek':dek,'ap':ap,'fnv1a':fnv1a,'fnv1x':fnv1a_alt,'crc32':crc,'adler':adler,
         'djb2':lambda b: bkdr(b,33)|5381 if False else __import__('functools').reduce(lambda h,c:((h*33)+c)&0xffffffff,b,5381),
         'java':lambda b: __import__('functools').reduce(lambda h,c:(31*h+c)&0xffffffff,b,0)}
encs = {'u8':lambda s:s.encode(),'u16':lambda s:s.encode('utf-16-le'),'u16be':lambda s:s.encode('utf-16-be')}
best=[]
for an,f in algos.items():
    for en,ef in encs.items():
        hits=sum(1 for s in names if f(ef(s)) in keys)
        if hits: best.append((an,en,hits))
print('hits:', sorted(best, key=lambda x:-x[2])[:10])
print('total names', len(names), 'keys', len(keys))
