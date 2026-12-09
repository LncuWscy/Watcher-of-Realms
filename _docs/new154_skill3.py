# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
t=load(NEW,'Skill')
print('schema names', [f['name'] for f in t['schema']][:6])
print('row keys', list(t['rows'][0].keys()))
print('dict0', t['dict'][:2], 'keytypes', t['dict_key_types'])
