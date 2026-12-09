# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def probe(d,nm):
    t=delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
    print(nm, 'rows', len(t['rows'] or []), 'reason', t['reason'][:80])
    print('   schema', [(f['name'],f['kind']) for f in (t['schema'] or [])][:10])
for nm in ('Skin','Stage','Skill','Artifact'):
    print('--- NEW', nm); probe(NEW,nm)
    print('--- OLD', nm); probe(OLD,nm)
