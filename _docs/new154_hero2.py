# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD = r'D:\Yx\WOR\_docs\muf'; NEW = r'D:\Yx\WOR\_docs\new154\muf'
def rows(d,nm):
    p=os.path.join(d,nm+'.bytes')
    t=delim.parse_table(open(p,'rb').read(), name=nm, decode=True)
    return t['rows'] or []
o={r['m_ID']:r for r in rows(OLD,'Unit')}
n={r['m_ID']:r for r in rows(NEW,'Unit')}
oh=[i for i,r in o.items() if r.get('m_Type')==1]
nh=[i for i,r in n.items() if r.get('m_Type')==1]
print('heroes old', len(oh), 'new', len(nh))
print('hero ids added', sorted(set(nh)-set(oh)))
print('hero ids removed', sorted(set(oh)-set(nh)))
print('max hero id old', max(oh), 'new', max(nh))
# check high id heroes
print('hero ids > 3000:', sorted([i for i in nh if i>3000])[:20])
# type1 quality distribution
import collections
print('q dist new heroes', collections.Counter(n[i].get('m_Quality') for i in nh))
