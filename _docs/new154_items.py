# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD = r'D:\Yx\WOR\_docs\muf'; NEW = r'D:\Yx\WOR\_docs\new154\muf'
def load(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return None
    return delim.parse_table(open(p,'rb').read(), name=nm, decode=True)
def rows(d,nm):
    t=load(d,nm)
    return t['rows'] if t and t.get('rows') else []

# Func new rows
fo={r.get('m_ID') or r.get('FuncID'):r for r in rows(OLD,'Func')}
fn=rows(NEW,'Func')
print('Func new:')
for r in fn:
    key = r.get('m_ID') or r.get('FuncID')
    if key not in fo:
        print('  ', {k:v for k,v in r.items() if isinstance(v,(int,str)) and not isinstance(v,list)})
print()
# Item new rows
io_=rows(OLD,'Item'); inew=rows(NEW,'Item')
oid={r.get('m_ItemId') for r in io_}
print('Item new (id, type, quality, res):')
cnt=0
for r in inew:
    if r.get('m_ItemId') not in oid:
        print('  ', r.get('m_ItemId'), 'type', r.get('m_ItemType'), 'q', r.get('m_Quality'), 'res', r.get('m_ItemRes'))
        cnt+=1
print('count', cnt)
