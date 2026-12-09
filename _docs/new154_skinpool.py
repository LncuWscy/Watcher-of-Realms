# -*- coding: utf-8 -*-
import os, sys, json, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def pool(d,nm):
    b=open(os.path.join(d,nm+'.bytes'),'rb').read()
    t=delim.parse_table(b, name=nm, decode=False)
    return t['pool']
def dicts(d,nm):
    b=open(os.path.join(d,nm+'.bytes'),'rb').read()
    t=delim.parse_table(b, name=nm, decode=False)
    return t['dict'], t['pool']
# Skin pool contains skin names for new skins
d,p = dicts(NEW,'Skin')
print('Skin dict entries', len(d), 'pool', len(p))
for sid in (24341000,24351000,24321000,26495000,26496000,2376000,2383000,2390000,237111000,229611000):
    for e in d:
        if e['key'][0]==sid:
            off=e['off']; end=e['end']
            b=open(os.path.join(NEW,'Skin.bytes'),'rb').read()
            # first fields: m_SkinType(int), m_ID? Actually key is first col; row starts with next field
            print(sid, 'rowlen', end-off, 'hex', b[off:off+24].hex())
            break
print()
print('--- pools containing 26495/26496 etc ---')
for nm in ('Skin','Unit','Item'):
    pp=pool(NEW,nm)
    hits=[s for s in pp if any(k in str(s) for k in ('2649','2650','2434','2435'))]
    print(nm, hits[:10])
