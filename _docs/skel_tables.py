# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E
NEW = r'D:\Yx\WOR\_docs\new154\muf'
for nm in ('LittleSkeletonHeroGallery','LittleSkeletonBook','LittleSkeletonMercenary','SkeletonUnit','LittleSkeletonUnityPackage'):
    p = os.path.join(NEW, nm + '.bytes')
    if not os.path.exists(p): print(nm, 'missing'); continue
    t = delim.parse_table(open(p,'rb').read(), name=nm, decode=False)
    print('===', nm, 'rows', t['row_count'], 'pool', len(t['pool']))
    print('   pool', t['pool'][:12])