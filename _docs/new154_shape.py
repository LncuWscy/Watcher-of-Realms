# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD = r'D:\Yx\WOR\_docs\muf'; NEW = r'D:\Yx\WOR\_docs\new154\muf'
def keys(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return None
    t=delim.parse_table(open(p,'rb').read(), name=nm, decode=False)
    return [e['key'][0] for e in t['dict']], t
for nm in ('ShapeBase','HeroShape','ShapeSkin','HeroShapeEvolution','ShapeStoneQuality','ShapeStoneMasterAttrPool','EvolutionCost','LittleSkeletonMercenary','LittleSkeletonlevel','SkeletonUnit'):
    o=keys(OLD,nm); n=keys(NEW,nm)
    if not n: print(nm,'missing in new'); continue
    nk,tn=n
    if o:
        ok,_=o
        add=sorted(set(nk)-set(ok)); rem=sorted(set(ok)-set(nk))
        print('===',nm,'old',len(ok),'new',len(nk),'+%d -%d'%(len(add),len(rem)))
        print('   added', add[:60])
        if rem: print('   removed', rem[:30])
    else:
        print('===',nm,'NEW TABLE rows',len(nk), 'sample', nk[:20], 'pool', len(tn['pool']), 'reason', tn['reason'])
