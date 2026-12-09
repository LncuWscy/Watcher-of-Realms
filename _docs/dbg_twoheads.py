# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW = r'D:\Yx\WOR\_docs\new154\muf'
b = open(os.path.join(NEW,'TwoHeadsBase.bytes'),'rb').read()
t = delim.parse_table(b, name='TwoHeadsBase', decode=True)
print('rows', len(t['rows']), 'reason', t['reason'])
print('schema', [(f['name'],f['kind'],f['sub']) for f in (t['schema'] or [])])
print('row0', t['rows'][0] if t['rows'] else None)
print()
b2 = open(os.path.join(r'D:\Yx\WOR\_docs\muf','TwoHeadsBase.bytes'),'rb').read()
t2 = delim.parse_table(b2, name='TwoHeadsBase', decode=True)
print('OLD rows', len(t2['rows']), t2['reason'])
print('OLD schema', [(f['name'],f['kind'],f['sub']) for f in (t2['schema'] or [])])
print('OLD row0', t2['rows'][0] if t2['rows'] else None)
