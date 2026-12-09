# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
for nm in ('CommonConfig','DLCConfig','GVGMiniMap','SceneMiniMapConfig','SpecailEffectList','SubTitileGC','UISfxes','TwoHeadsBase','GalleryEquip','EquipSuitDescribe'):
    for tag,d in (('OLD',OLD),('NEW',NEW)):
        p=os.path.join(d,nm+'.bytes')
        if not os.path.exists(p): print(nm,tag,'missing'); continue
        b=open(p,'rb').read()
        try:
            t=delim.parse_table(b, name=nm, decode=False)
        except Exception as e:
            print(nm,tag,'EXC',e); continue
        print('%-20s %s keytypes=%-18s rows=%-5s mode=%-7s dict0=%s' % (
            nm, tag, t.get('dict_key_types'), t['row_count'], t.get('dict_mode'),
            (t['dict'][0] if t['dict'] else None)))
