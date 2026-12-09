# -*- coding: utf-8 -*-
import os, sys, json
os.environ['WOR_DUMP_CS'] = r'D:\Yx\WOR\WOR_Offline\il2cpp154\dump.cs'
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
delim.FIELDS_JSON = r'D:\Yx\WOR\_docs\cdat_fields154.json'
NEW = r'D:\Yx\WOR\_docs\new154\muf'
for nm in ('Stage','Skin','StageWave','Unit','Item','Skill','HeroShape','ShapeBase'):
    t = delim.parse_table(open(os.path.join(NEW, nm+'.bytes'),'rb').read(), name=nm, decode=True)
    print('%-12s rows=%-6d reason=%s' % (nm, len(t['rows'] or []), (t['reason'] or '')[:50]))
