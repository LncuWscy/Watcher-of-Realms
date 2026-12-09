# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
OLD = r'D:\Yx\WOR\_docs\muf'
for nm in ('Unit','Item','Skin','Skill','Stage','StageWave','Chapter','Lottery','Shop','Func','HeroShape','ShapeBase','DropGroup','Quest'):
    b = open(os.path.join(OLD, nm + '.bytes'), 'rb').read()
    lay = E.parse_layout(b)
    nk = (lay['dbs']//lay['ec']//4) - 1 if lay['ec'] else 0
    out, d = E.rebuild(b, lay, [], [], nk)
    print('%-14s delta=%d identical=%s' % (nm, d, out == b))
