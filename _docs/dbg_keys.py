# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E
OLD = r'D:\Yx\WOR\_docs\muf'
for nm in ('CommonConfig','DLCConfig','GVGMiniMap','SceneMiniMapConfig','SpecailEffectList','SubTitileCG','UISfxes','TwoHeadsBase','GalleryEquip'):
    b = open(os.path.join(OLD,nm+'.bytes'),'rb').read()
    lay = E.parse_layout(b)
    per = lay['dbs']//lay['ec'] if lay['ec'] else 0
    print('%-20s ec=%-6d dbs=%-7d per=%s flags2=%s' % (nm, lay['ec'], lay['dbs'], per, lay['flags2']))
    if per and per % 4 == 0:
        vals = struct.unpack_from('<%dI' % (per//4), b, lay['C']+8)
        print('    first entry u32s', vals)
    else:
        print('    first 24 bytes of dict', b[lay['C']+8:lay['C']+32].hex())
