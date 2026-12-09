# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E, muf_encode_varlen as V
for nm in ('CommonConfig','DLCConfig','GVGMiniMap','SceneMiniMapConfig','SpecailEffectList','UISfxes','Subtitles'):
    b = open(os.path.join(r'D:\Yx\WOR\_docs\muf', nm+'.bytes'),'rb').read()
    lay = E.parse_layout(b)
    t = delim.parse_table(b, name=nm, decode=False)
    kt = t['dict_key_types']
    out, d = V.rebuild_varlen(b, lay, [], [], kt)
    print('%-20s kt=%-12s delta=%d identical=%s' % (nm, kt, d, out==b))
