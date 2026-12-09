# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
t=load(NEW,'ChapterType')
print('ChapterType rowkeys', list(t['rows'][0].keys())[:8])
kf=[k for k in t['rows'][0] if 'ID' in k.upper() or 'Id' in k][:3]
print('candidate keys', kf)
o=load(OLD,'ChapterType')
okeys={r.get(kf[0]) for r in o['rows']} if kf else set()
for r in t['rows']:
    k=r.get(kf[0]) if kf else None
    if k not in okeys:
        print('  NEW ChapterType', {kk:vv for kk,vv in r.items() if not isinstance(vv,list)})
print()
# what type is 223 / 47 / 610
for r in t['rows']:
    if r.get(kf[0]) in (223,47,610,10):
        print('  type', r.get(kf[0]), {kk:vv for kk,vv in r.items() if not isinstance(vv,list)})
