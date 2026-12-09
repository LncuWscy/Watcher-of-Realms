# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def rows(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return []
    t=delim.parse_table(open(p,'rb').read(), name=nm, decode=True)
    return t['rows'] or []
def keyed(d,nm,key):
    out={}
    for r in rows(d,nm):
        k=r.get(key)
        out.setdefault(k,[]).append(r)
    return out

print('=== main story chapters (ChapterTypeId==10) ===')
for tag,d in (('OLD',OLD),('NEW',NEW)):
    ch=rows(d,'Chapter')
    main=[r for r in ch if r.get('m_ChapterTypeId')==10]
    print(tag, 'main chapters', len(main), 'ids', sorted(r['m_ChapterId'] for r in main))
print()
print('=== Stage per chapter: new main chapter counts ===')
for tag,d in (('OLD',OLD),('NEW',NEW)):
    st=rows(d,'Stage')
    import collections
    c=collections.Counter()
    for r in st:
        sid=r.get('m_StageId')
        if isinstance(sid,int) and 1000000 <= sid < 2000000:
            c[sid//1000]+=1
    print(tag, dict(sorted(c.items())))
print()
print('=== new Lottery rows (id, type, cost, hero/guarantee) ===')
o={r.get('m_ID'):r for r in rows(OLD,'Lottery')}
for r in rows(NEW,'Lottery'):
    k=r.get('m_ID')
    if k not in o:
        print('  ', {kk:vv for kk,vv in r.items() if isinstance(vv,(int,str)) and kk not in ('m_mName',)})
