# -*- coding: utf-8 -*-
import os, sys, struct, zlib, itertools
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
names = [e['key'][0] for e in ui['dict']][:300]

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

best=[]
for seed in list(range(0,64))+[0x811c9dc5, 5381, 0xdeadbeef]:
    for nm,fn in (('murmur3',lambda b,s=seed: murmur3(b,s)), ('xxh32',lambda b,s=seed: xxh32(b,s))):
        hits=sum(1 for s in names if fn(s.encode()) in keys)
        if hits: best.append((nm,hex(seed),hits))
print('seeded hits', best[:10])
# crc32 variants
for nm,fn in (('crc32',lambda b: zlib.crc32(b)&0xffffffff),
              ('crc32_utf16',lambda b: zlib.crc32(b.decode('utf-8').encode('utf-16-le'))&0xffffffff)):
    hits=sum(1 for s in names if fn(s.encode()) in keys)
    print(nm, hits)
# test name transforms with crc32
transforms = {
 'as-is': lambda s: s,
 'lower': lambda s: s.lower(),
 'upper': lambda s: s.upper(),
 'stripForm': lambda s: s[5:] if s.startswith('Form_') else s,
 'dot': lambda s: s.replace('_','.'),
}
for tn, tf in transforms.items():
    hits = sum(1 for s in names if (zlib.crc32(tf(s).encode())&0xffffffff) in keys)
    print('crc32/'+tn, hits)
