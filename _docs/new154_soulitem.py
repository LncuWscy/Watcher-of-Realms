# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def keys(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return []
    t=delim.parse_table(open(p,'rb').read(), name=nm, decode=False)
    return [e['key'][0] for e in t['dict']]

# items: new hero-soul / shape items
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
it=load(NEW,'Item'); oi={r.get('m_ItemId') for r in load(OLD,'Item')['rows']}
new=[r for r in it['rows'] if r.get('m_ItemId') not in oi]
print('=== new items with res containing 2346/2366/2371/2376/2383/2390/2434/2435 ===')
for r in new:
    res=str(r.get('m_ItemRes') or '')
    if any(x in res for x in ('2346','2366','2371','2376','2383','2390','2434','2435','2174','2132','2250','2119')):
        print('  ', r.get('m_ItemId'), r.get('m_ItemType'), res)
print()
print('=== new item type 7 (soul/魂石?) ids ===')
for r in new:
    if r.get('m_ItemType')==7:
        print('  ', r.get('m_ItemId'), r.get('m_Quality'), r.get('m_ItemRes'))
