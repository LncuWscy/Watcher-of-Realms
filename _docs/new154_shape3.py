# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'
def load(nm):
    return delim.parse_table(open(os.path.join(NEW,nm+'.bytes'),'rb').read(), name=nm, decode=True)
t=load('ShapeBase')
print('keys sample', list(t['rows'][0].keys())[:8])
for r in t['rows']:
    if r.get('m_ID') in (21191,21192,21321,21322,21741,21742,22501,22502):
        print(r.get('m_ID'), 'serial', r.get('m_SerialNumber'), 'unlock', r.get('m_UnlockItem'), 'icon', r.get('m_Icon'),
              'range', r.get('m_AttackRangeChange'), 'param', str(r.get('m_Param'))[:60])
