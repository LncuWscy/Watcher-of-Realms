# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def rows(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return []
    return delim.parse_table(open(p,'rb').read(), name=nm, decode=True)['rows'] or []
st=rows(NEW,'Stage')
print('new Stage rows', len(st), 'keys sample', list(st[0].keys())[:12] if st else None)
ids=[r.get('m_StageId') for r in st if isinstance(r.get('m_StageId'), int)]
print('sample stage ids', ids[:10], 'count int ids', len(ids))
c=collections.Counter(i//1000 for i in ids if 1000000<=i<2000000)
print('main-range chapter buckets', dict(sorted(c.items())))
c2=collections.Counter(i//1000 for i in ids if 9000000<=i<10000000)
print('9xxxxx buckets', dict(sorted(c2.items())))
