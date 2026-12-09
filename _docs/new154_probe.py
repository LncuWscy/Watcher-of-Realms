# -*- coding: utf-8 -*-
import os, sys, json, io
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD = r'D:\Yx\WOR\_docs\muf'; NEW = r'D:\Yx\WOR\_docs\new154\muf'
def load(d,name):
    return delim.parse_table(open(os.path.join(d,name+'.bytes'),'rb').read(), name=name, decode=True)
n=load(NEW,'Unit')
print('keys', list(n.keys()))
print('row0 type', type(n['rows'][0]))
r0=n['rows'][0]
if isinstance(r0, dict):
    print(list(r0.items())[:12])
else:
    print(r0[:12])
print('schema0', n['schema'][:5] if n.get('schema') else None)
