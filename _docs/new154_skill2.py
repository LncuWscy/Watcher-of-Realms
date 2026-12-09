# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)

# Skill key field
t=load(NEW,'Skill')
print('Skill key fields', t.get('dict_key_types'), 'first row keys', list(t['rows'][0].keys())[:4])
sk={}
for r in t['rows']:
    k = r.get('m_SkillId') or r.get('m_ID') or r.get('SkillId')
    sk[k]=r
o={}
for r in load(OLD,'Skill')['rows']:
    k = r.get('m_SkillId') or r.get('m_ID') or r.get('SkillId')
    o[k]=r
newsk=[k for k in sk if k not in o]
print('new skills', len(newsk), 'sample', sorted(newsk)[:10])
import collections
print('by prefix', dict(sorted(collections.Counter(str(k)[:4] for k in newsk if k).items())))

# items: look for 魂石-ish res
it=load(NEW,'Item')
res=[(r.get('m_ItemId'), r.get('m_ItemRes')) for r in it['rows']]
hits=[x for x in res if x[1] and any(s in str(x[1]) for s in ('soul','Soul','hui','Hui','stone','Stone'))]
print('item res with soul/stone', len(hits), hits[:20])
# item ids near 2346/2371
near=[x for x in res if isinstance(x[0],int) and 234000 <= x[0] <= 239000]
print('item ids 234000-239000', near[:20])
