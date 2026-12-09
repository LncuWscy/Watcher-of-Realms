# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def rows(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return []
    return delim.parse_table(open(p,'rb').read(), name=nm, decode=True)['rows'] or []

print('=== DLCConfig new keys ===')
o={r.get('m_ID') or r.get('Config') or r.get('m_Key'):r for r in rows(OLD,'DLCConfig')}
for r in rows(NEW,'DLCConfig'):
    k=r.get('m_ID') or r.get('Config') or r.get('m_Key')
    if k not in o: print('  ', {kk:vv for kk,vv in r.items() if isinstance(vv,(int,str,float))})
print()
print('=== ChapterType new rows ===')
oc={r.get('m_ChapterTypeId'):r for r in rows(OLD,'ChapterType')}
for r in rows(NEW,'ChapterType'):
    if r.get('m_ChapterTypeId') not in oc: print('  ', {kk:vv for kk,vv in r.items() if isinstance(vv,(int,str,float))})
print()
print('=== Func new rows ===')
of={r.get('m_ID'):r for r in rows(OLD,'Func')}
for r in rows(NEW,'Func'):
    if r.get('m_ID') not in of: print('  ', {kk:vv for kk,vv in r.items() if isinstance(vv,(int,str,float))})
print()
print('=== hero_localization_updates ids ===')
p=r'D:\Yx\WOR\WOR_Offline\server\hero_localization_updates.json'
d=json.load(open(p,encoding='utf-8'))
print(sorted((d.get('tables') or {}).get('Unit',{}).keys()))
