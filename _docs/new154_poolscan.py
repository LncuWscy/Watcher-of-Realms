# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW = r'D:\Yx\WOR\_docs\new154\muf'
hits = {}
for f in sorted(os.listdir(NEW)):
    if not f.endswith('.bytes'): continue
    nm = f[:-6]
    b = open(os.path.join(NEW,f),'rb').read()
    d = delim.parse_table(b, name=nm, decode=False)
    for s in d['pool']:
        if isinstance(s,str) and ('m_mName' in s or 'Unit_' in s or '_m_m' in s):
            hits.setdefault(nm, []).append(s)
print('tables with key-like pool strings:', list(hits)[:20])
for nm, ss in list(hits.items())[:6]:
    print(nm, ss[:8])
