# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'
b=open(os.path.join(NEW,'Stage.bytes'),'rb').read()
d=delim.parse_table(b, name='Stage', decode=True)
print('rows', len(d['rows'] or []), 'reason', d['reason'])
print('schema', [(f['name'],f['kind']) for f in (d['schema'] or [])][:14])
print('dict0', d['dict'][:2])
