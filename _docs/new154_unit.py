# -*- coding: utf-8 -*-
import os, sys, json, io
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim

OLD = r'D:\Yx\WOR\_docs\muf'
NEW = r'D:\Yx\WOR\_docs\new154\muf'

def load(d, name):
    p = os.path.join(d, name + '.bytes')
    b = open(p,'rb').read()
    return delim.parse_table(b, name=name, decode=True)

for nm in ('Unit','Skin','Item'):
    o = load(OLD, nm); n = load(NEW, nm)
    print(nm, 'old rows', len(o.get('rows') or []), o.get('reason'), '| new rows', len(n.get('rows') or []), n.get('reason'))
    print('  hdr old', (o.get('schema') and [f['name'] for f in o['schema']][:8]))
