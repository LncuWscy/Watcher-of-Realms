# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def load(d,nm):
    p=os.path.join(d,nm+'.bytes')
    return delim.parse_table(open(p,'rb').read(), name=nm, decode=True)

print('=== Func 229-232 (new) ===')
t=load(NEW,'Func')
for r in t['rows']:
    if r.get('m_ID') in (229,230,231,232):
        print('  ', {k:v for k,v in r.items() if not isinstance(v,list)})
print('   pool sample', t['pool'][:10])
print()
print('=== ShapeBase new (21191..22502) ===')
t=load(NEW,'ShapeBase')
print('   hdr', [f['name'] for f in t['schema']][:20])
for r in t['rows']:
    if r.get('m_ID') in (21191,21192,21321,21322,21741,21742,22501,22502):
        print('  ', {k:v for k,v in r.items() if not isinstance(v,list)})
print()
print('=== HeroShape new (2119,2132,2174,2250) ===')
t=load(NEW,'HeroShape')
print('   hdr', [f['name'] for f in t['schema']][:16])
for r in t['rows']:
    if r.get('m_ID') in (2119,2132,2174,2250):
        print('  ', {k:v for k,v in r.items() if not isinstance(v,list)})
