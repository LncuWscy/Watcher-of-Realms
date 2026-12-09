# -*- coding: utf-8 -*-
import zlib, struct, itertools

TARGET = 3843217805
uid = '1000'

def fnv1a(b, seed=0x811c9dc5):
    h = seed
    for c in b: h ^= c; h = (h * 0x01000193) & 0xffffffff
    return h
def fnv1(b, seed=0x811c9dc5):
    h = seed
    for c in b: h = (h * 0x01000193) & 0xffffffff; h ^= c
    return h
def djb2(b):
    h = 5381
    for c in b: h = ((h*33) + c) & 0xffffffff
    return h
def djb2x(b):
    h = 5381
    for c in b: h = ((h*33) ^ c) & 0xffffffff
    return h
def sdbm(b):
    h = 0
    for c in b: h = (c + (h<<6) + (h<<16) - h) & 0xffffffff
    return h
def java(b):
    h = 0
    for c in b: h = (31*h + c) & 0xffffffff
    return h
def crc32(b): return zlib.crc32(b) & 0xffffffff
def netstr(s):
    h1 = (5381 << 16) + 5381; h2 = h1
    b = s.encode('utf-16-le')
    ch = [b[i] | (b[i+1] << 8) for i in range(0, len(b), 2)]
    i = 0; n = len(ch)
    while n > 1:
        h1 = ((((h1 << 5) + h1 + (h1 >> 27)) & 0xffffffff) ^ ch[i]) & 0xffffffff
        h2 = ((((h2 << 5) + h2 + (h2 >> 27)) & 0xffffffff) ^ ch[i+1]) & 0xffffffff
        i += 2; n -= 2
    if n > 0:
        h1 = ((((h1 << 5) + h1 + (h1 >> 27)) & 0xffffffff) ^ ch[i]) & 0xffffffff
    return (h1 + (h2 * 1566083941)) & 0xffffffff
def murmur3(data, seed=0):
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

algos = {'crc32':crc32,'fnv1a':fnv1a,'fnv1':fnv1,'djb2':djb2,'djb2x':djb2x,'sdbm':sdbm,'java':java,'murmur3':murmur3}

seps = ['_', '.', ':', '|', '/', '#', '-', '']
tmpls = []
for s in seps:
    tmpls += ['Unit'+s+'m_mName'+s+uid, 'Unit'+s+uid+s+'m_mName', 'm_mName'+s+uid,
              'Unit'+s+'m_mName'+s+uid, uid+s+'Unit'+s+'m_mName']
tmpls += ['Unit_m_mName_%s' % uid, 'Unitm_mName'+uid, 'Unit_m_mName', 'm_mName']

found = []
for t in tmpls:
    for enc in ('utf-8','utf-16-le','ascii'):
        try: b = t.encode(enc)
        except Exception: continue
        for name, f in algos.items():
            v = f(b)
            if v == TARGET: found.append((t, enc, name))
    v = netstr(t)
    if v == TARGET: found.append((t, 'utf16', 'netstr'))
print('found', found)
print('sanity: netstr of a known name key sample:')
for t in tmpls[:6]:
    print(repr(t), hex(netstr(t)))
