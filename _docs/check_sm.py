# -*- coding: utf-8 -*-
import json, os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
sys.path.insert(0, r'D:\Yx\WOR\_docs')
import roundtrip_gate as G
for nm in ('ShowMessage','MultiLanguage','Nationality','Unit','Item','Skill'):
    try:
        r = G.roundtrip_ok(nm)
        print('%-16s %s %s' % (nm, 'OK' if r[0] else 'FAIL', r[1][:60]))
    except Exception as e:
        print('%-16s EXC %s' % (nm, str(e)[:60]))