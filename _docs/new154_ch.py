# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW = r'D:\Yx\WOR\_docs\new154\muf'
def load(nm):
    return delim.parse_table(open(os.path.join(NEW,nm+'.bytes'),'rb').read(), name=nm, decode=True)
ch = load('Chapter'); st = load('Stage')
print('Chapter rows', len(ch['rows']), ch['reason'])
hdr = [f['name'] for f in ch['schema']]
print('Chapter hdr', hdr)
idx = {r['m_ChapterId']: r for r in ch['rows'] if 'm_ChapterId' in r}
for cid in (4701, 5402, 5403, 9071, 9072, 9073, 9074):
    r = idx.get(cid)
    print(cid, {k:v for k,v in (r or {}).items() if not k.startswith('m_m')})
print()
sh = [f['name'] for f in st['schema']]
print('Stage hdr first 40', sh[:40])
sid = {r['m_StageId']: r for r in st['rows'] if 'm_StageId' in r}
for s in (4701001, 5401002, 6201053, 9071001, 9074003, 8001001):
    r = sid.get(s)
    print(s, {k:v for k,v in (r or {}).items() if not k.startswith('m_m')} if r else 'MISSING')
