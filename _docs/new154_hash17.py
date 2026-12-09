# -*- coding: utf-8 -*-
import hashlib, struct, zlib
TESTS = [('Unit_m_mName_1000', 3843217805), ('Unit_m_mName_4010', 1853646361),
         ('高模空单位', 3843217805), ('远古石像', 1853646361), ('美国', 390050034)]
algos = ['md5','sha1','sha256','sha512','blake2b','blake2s','sha3_256']
hits=[]
for s,t in TESTS:
    for enc in ('utf-8','utf-16-le'):
        b=s.encode(enc)
        for a in algos:
            try:
                d=getattr(hashlib,a)(b).digest()
            except Exception: continue
            for off in range(0, len(d)-3, 4):
                for e in ('<','>'):
                    if struct.unpack(e+'I', d[off:off+4])[0]==t:
                        hits.append((s,enc,a,off,e))
    # crc64-ish: adler/crc combos
    b=s.encode()
    for init in (0,0xffffffff):
        crc=init
        for c in b:
            crc^=c
            for _ in range(8): crc=(crc>>1)^(0xEDB88320 if crc&1 else 0)
        if (crc & 0xffffffff)==t or ((crc^0xffffffff)&0xffffffff)==t: hits.append((s,'crc_manual',init))
print('hits', hits)
print('none' if not hits else '')
