# -*- coding: utf-8 -*-
TARGET = 1853646361   # Unit id 4010 -> 远古石像
ID = '4010'

def u16(s):
    b = s.encode('utf-16-le')
    return [b[i] | (b[i+1] << 8) for i in range(0, len(b), 2)]

def netstr_utf16(s):
    h1 = (5381 << 16) + 5381; h2 = h1
    ch = u16(s); i = 0; n = len(ch)
    while n > 1:
        h1 = ((((h1 << 5) + h1 + (h1 >> 27)) & 0xffffffff) ^ ch[i]) & 0xffffffff
        h2 = ((((h2 << 5) + h2 + (h2 >> 27)) & 0xffffffff) ^ ch[i+1]) & 0xffffffff
        i += 2; n -= 2
    if n > 0:
        h1 = ((((h1 << 5) + h1 + (h1 >> 27)) & 0xffffffff) ^ ch[i]) & 0xffffffff
    return (h1 + (h2 * 1566083941)) & 0xffffffff

def netstr_bytes(s):
    # same algorithm over raw bytes
    b = list(s.encode('utf-8'))
    h1 = (5381 << 16) + 5381; h2 = h1
    i = 0; n = len(b)
    while n > 1:
        h1 = ((((h1 << 5) + h1 + (h1 >> 27)) & 0xffffffff) ^ b[i]) & 0xffffffff
        h2 = ((((h2 << 5) + h2 + (h2 >> 27)) & 0xffffffff) ^ b[i+1]) & 0xffffffff
        i += 2; n -= 2
    if n > 0:
        h1 = ((((h1 << 5) + h1 + (h1 >> 27)) & 0xffffffff) ^ b[i]) & 0xffffffff
    return (h1 + (h2 * 1566083941)) & 0xffffffff

tables = ['Unit','unit']
fields = ['m_mName','m_mname','mName','m_name','name','m_mHeroName']
prefixes = []
for t in tables:
    for f in fields:
        for sep in ['_','.',':','|','/','#','-','']:
            prefixes.append(t+sep+f+sep)
            prefixes.append(t+sep+ID+sep+f)
            prefixes.append(f+sep+t+sep)
        prefixes.append(t+f)
        prefixes.append(f+t)
hits = []
for p in prefixes:
    s = p + ID
    for fn in (netstr_utf16, netstr_bytes):
        if fn(s) == TARGET:
            hits.append((s, fn.__name__))
    # also id first
    s2 = ID + p
    for fn in (netstr_utf16, netstr_bytes):
        if fn(s2) == TARGET:
            hits.append((s2, fn.__name__))
print('hits', hits)
print('check known:', hex(netstr_utf16('Unit_m_mName_4010')), hex(netstr_bytes('Unit_m_mName_4010')))
