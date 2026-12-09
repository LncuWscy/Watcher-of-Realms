# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'
def load(nm):
    return delim.parse_table(open(os.path.join(NEW,nm+'.bytes'),'rb').read(), name=nm, decode=True)
t=load('UILanguage')
keys=[e['key'][0] for e in t['dict']]
cand=[k for k in keys if 'Skeleton' in k or 'Gallery' in k or 'Endless' in k or 'Corridor' in k]
print(len(cand))
for k in cand[:60]: print('  ', k)
