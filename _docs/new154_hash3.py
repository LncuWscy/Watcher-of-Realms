# -*- coding: utf-8 -*-
import zlib, struct, itertools

TARGET = 3843217805
cands = []
ids = ['1000']
names = ['Unit_m_mName_1000','Unit.m_mName.1000','Unit_m_mName1000','m_mName_1000',
         'Unit_m_mName#1000','Unit|m_mName|1000','Unit_m_mName_1000_','unit_m_mname_1000',
         'Unit_m_mName_1000\n','Unit_m_mName_1000\x00','Unit/m_mName/1000']

def crc32_variants(s):
    b = s.encode('utf-8')
    out = {}
    out['crc32'] = zlib.crc32(b) & 0xffffffff
    out['crc32_not'] = (~zlib.crc32(b)) & 0xffffffff
    out['crc32_0init'] = 0
    # crc32 with init 0xFFFFFFFF and no final xor
    crc = 0xffffffff
    for ch in b:
        crc ^= ch
        for _ in range(8):
            crc = (crc >> 1) ^ (0xEDB88320 if crc & 1 else 0)
    out['crc32_nofinal'] = crc & 0xffffffff
    return out

def unity_hash(s):
    # Unity Animator.StringToHash (common reverse-engineered form)
    h = 0
    for ch in s:
        h = (ord(ch) + (h << 5)) & 0xffffffff
        h = (h ^ (h >> 27)) & 0xffffffff  # variant
    return h

def unity_hash2(s):
    h = 0
    for ch in s:
        h = ((h << 5) + h + ord(ch)) & 0xffffffff
    return h

def fnv1a(s, seed=0x811c9dc5):
    h = seed
    for ch in s.encode('utf-8'):
        h ^= ch; h = (h * 0x01000193) & 0xffffffff
    return h

for s in names:
    vals = {}
    vals.update(crc32_variants(s))
    vals['unity1'] = unity_hash(s)
    vals['unity2'] = unity_hash2(s)
    vals['fnv1a'] = fnv1a(s)
    hits = [k for k,v in vals.items() if v == TARGET]
    print(repr(s), 'HIT' if hits else '', hits)
    if not hits:
        print('   ', {k:hex(v) for k,v in vals.items()})
