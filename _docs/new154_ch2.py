# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'
def load(nm):
    return delim.parse_table(open(os.path.join(NEW,nm+'.bytes'),'rb').read(), name=nm, decode=True)
ch={r['m_ChapterId']:r for r in load('Chapter')['rows']}
for cid in (4701,5401,5402,5403,9071,9072,9073,9074):
    r=ch.get(cid)
    if r: print(cid, 'type', r.get('m_ChapterTypeId'), 'ggt', r.get('m_GraphicGroupTextId'), 'team', r.get('m_ChapterTeamID'), 'loading', r.get('m_DefaultLoadingGroup'))
print()
g=load('GraphicGroupText')
print('GraphicGroupText keys sample', [e['key'] for e in g['dict']][:8], 'pool', g['pool'][:6])
