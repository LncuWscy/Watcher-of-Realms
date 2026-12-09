# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW = r'D:\Yx\WOR\_docs\new154\muf'
hits = {}
errs = []
for f in sorted(os.listdir(NEW)):
    if not f.endswith('.bytes'): continue
    nm = f[:-6]
    b = open(os.path.join(NEW,f),'rb').read()
    try:
        d = delim.parse_table(b, name=nm, decode=False)
    except Exception as e:
        errs.append((nm, str(e)[:60])); continue
    for s in d['pool']:
        if isinstance(s,str) and ('m_mName' in s or s.startswith('Unit_')):
            hits.setdefault(nm, []).append(s)
print('errors', len(errs), errs[:10])
print('tables with key-like pool strings:', len(hits))
for nm, ss in list(hits.items())[:10]:
    print(nm, ss[:6])
