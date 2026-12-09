# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
t=load(NEW,'ChapterType'); o=load(OLD,'ChapterType')
print('old rows', len(o['rows']), 'new', len(t['rows']))
ok={r.get('ChapterTypeId') for r in o['rows']}
for r in t['rows']:
    if r.get('ChapterTypeId') not in ok:
        print('NEW type', {kk:vv for kk,vv in r.items() if not isinstance(vv,list)})
print()
for r in t['rows']:
    if r.get('ChapterTypeId') in (10, 223, 47, 610):
        print('type', r.get('ChapterTypeId'), 'assoc', r.get('m_ChapterTypeAssociatedId'), 'order', r.get('m_ChapterTypeOrder'),
              'diff', r.get('m_DifficultyOrder'), 'open', r.get('m_OpenPara'))
