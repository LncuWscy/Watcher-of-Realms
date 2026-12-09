# -*- coding: utf-8 -*-
import os, sys, json, struct, zlib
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
print('lang keys', len(keys), 'ui names', len(names), 'sample', names[:3])

def u16(s):
    b=s.encode('utf-16-le'); return [b[i]|(b[i+1]<<8) for i in range(0,len(b),2)]
def fnv1a(b):
    h=2166136261
    for c in b: h=((h^c)*16777619)&0xffffffff
    return h
def djb2(b):
    h=5381
    for c in b: h=((h*33)+c)&0xffffffff
    return h
def net(s):
    ch=u16(s); h1=(5381<<16)+5381; h2=h1; i=0; n=len(ch)
    while n>1:
        h1=((((h1<<5)+h1+(h1>>27))&0xffffffff)^ch[i])&0xffffffff
        h2=((((h2<<5)+h2+(h2>>27))&0xffffffff)^ch[i+1])&0xffffffff
        i+=2; n-=2
    if n>0: h1=((((h1<<5)+h1+(h1>>27))&0xffffffff)^ch[i])&0xffffffff
    return (h1+h2*1566083941)&0xffffffff
def mono(s):
    h=0
    for c in u16(s): h=((h<<5)-h+c)&0xffffffff
    return h

cands = {'crc32':lambda s: zlib.crc32(s.encode())&0xffffffff,'fnv1a':lambda s: fnv1a(s.encode()),
         'djb2':lambda s: djb2(s.encode()),'net':net,'mono':mono,
         'java':lambda s: __import__('functools').reduce(lambda h,c:(31*h+ord(c))&0xffffffff, s, 0)}
for nm,f in cands.items():
    hit = sum(1 for s in names[:200] if f(s) in keys)
    print(nm, 'hits', hit, '/200')
