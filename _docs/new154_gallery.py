# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
for nm in ('GalleryActivityBase','GalleryScore','GalleryPermanentbase','GalleryReward','GalleryEquip'):
    p=os.path.join(NEW,nm+'.bytes')
    if not os.path.exists(p): continue
    t=load(NEW,nm)
    print('===', nm, 'rows', len(t['rows']), 'pool', t['pool'][:8])
    for r in t['rows'][:4]:
        print('   ', {k:v for k,v in r.items() if not isinstance(v,list)})
