# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
# new item types
it=load(NEW,'Item'); oi=load(OLD,'Item')
ok={r.get('m_ItemId') for r in oi['rows']}
new=[r for r in it['rows'] if r.get('m_ItemId') not in ok]
print('new items by type', dict(sorted(collections.Counter(r.get('m_ItemType') for r in new).items())))
# shop new
sh=load(NEW,'Shop'); osh=load(OLD,'Shop')
okey={r.get('m_ID') for r in osh['rows']}
print()
print('=== new Shop rows ===')
for r in sh['rows']:
    if r.get('m_ID') not in okey:
        print('  ', {k:v for k,v in r.items() if isinstance(v,(int,str)) and not k.startswith('m_m')})
print()
print('=== DLCConfig vDLCUnfinishedEventType / uiDLCMiniMapBubbleScale ===')
for r in load(NEW,'DLCConfig')['rows']:
    if r.get('Config') in ('vDLCUnfinishedEventType','uiDLCMiniMapBubbleScale'):
        print('  ', r)
