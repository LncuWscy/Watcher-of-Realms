# -*- coding: utf-8 -*-
import json, io, os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
d = json.load(io.open(r'D:\Yx\WOR\_docs\new154\langseq.json', encoding='utf-8'))
old=set(v for k,v in d['old'])
newonly=sorted(set(v for k,v in d['new'] if v not in old and isinstance(v,str)))
for kw in ('骸','骨','佣兵','远征','探险','驻扎','前哨','坐骑','典籍','祈愿','皮肤','魂'):
    hits=[v for v in newonly if kw in v and len(v)<=30]
    print('##',kw,len(hits), hits[:8])
print()
NEW=r'D:\Yx\WOR\_docs\new154\muf'
def load(nm):
    return delim.parse_table(open(os.path.join(NEW,nm+'.bytes'),'rb').read(), name=nm, decode=True)
u={r['m_ID']:r for r in load('Unit')['rows']}
for i in (2901,2902,2903,2906,2904,2905):
    r=u.get(i)
    print(i, 'type', r.get('m_Type') if r else None, 'q', r.get('m_Quality') if r else None)
print()
# UILanguage pool names containing Skeleton
t=load('UILanguage')
sk=[s for s in t['pool'] if 'keleton' in s or 'Skeleton' in s]
print('UILanguage skeleton keys', sk[:20])
