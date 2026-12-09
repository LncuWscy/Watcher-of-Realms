# -*- coding: utf-8 -*-
import json, io, os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim

cfg = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
for nm in ('Unit','Item','Skill','Stage','StageWave','Skin','Shop','Lottery'):
    tb = cfg['tables'][nm]
    print('%-12s hdr=%-3d rows=%-6d' % (nm, len(tb['hdr']), len(tb['rows'])))
    print('   hdr', tb['hdr'][:6], '...', tb['hdr'][-3:])
    print('   row', tb['rows'][0][:6])
print()
# delim schema for same
b = open(r'D:\Yx\WOR\_docs\new154\muf\Unit.bytes','rb').read()
t = delim.parse_table(b, name='Unit', decode=True)
print('delim Unit schema', [f['name'] for f in t['schema']][:6], '...', [f['name'] for f in t['schema']][-3:])
print('delim Unit keys', t['dict_key_types'])
