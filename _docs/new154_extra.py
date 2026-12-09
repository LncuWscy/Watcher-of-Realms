# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
def keys(d,nm):
    t=delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=False)
    return [e['key'][0] for e in t['dict']]

print('=== ChapterType new 3 ===')
o={r.get('m_ChapterTypeId') or r.get('ID'):r for r in load(OLD,'ChapterType')['rows']}
for r in load(NEW,'ChapterType')['rows']:
    k=r.get('m_ChapterTypeId') or r.get('ID')
    if k not in o: print('  ', {kk:vv for kk,vv in r.items() if isinstance(vv,(int,str,float))})
print()
print('=== GalleryBossBase new ===')
o={r.get('m_ID'):r for r in load(OLD,'GalleryBossBase')['rows']}
for r in load(NEW,'GalleryBossBase')['rows']:
    if r.get('m_ID') not in o: print('  ', {kk:vv for kk,vv in r.items() if isinstance(vv,(int,str,float)) and not kk.startswith('m_m')})
print()
print('=== EquipBase schema key ===')
t=load(NEW,'EquipBase'); print('  keys', t['dict_key_types'], 'rowkeys', list(t['rows'][0].keys())[:5])
oe={r.get('m_EquipID') or r.get('m_ID'):r for r in load(OLD,'EquipBase')['rows']}
ne=[r for r in t['rows'] if (r.get('m_EquipID') or r.get('m_ID')) not in oe]
print('  new equips', len(ne))
for r in ne[:14]: print('   ', {kk:vv for kk,vv in r.items() if isinstance(vv,(int,str)) and not kk.startswith('m_m')})
print()
print('=== GalleryEquip / GalleryReward new counts ===')
for nm in ('GalleryEquip','GalleryReward','GalleryActivityBase'):
    a=set(keys(OLD,nm)); b=set(keys(NEW,nm))
    print('  %-20s +%d  %s' % (nm, len(b-a), sorted(b-a)[:12]))
print()
print('=== 9071 chapter stage ids ===')
st=set(keys(NEW,'Stage'))
print('  9071:', sorted(s for s in st if 9071000<=s<9072000))
print('  9072:', sorted(s for s in st if 9072000<=s<9073000))
print('  4701:', sorted(s for s in st if 4701000<=s<4702000))
print('  5401:', sorted(s for s in st if 5401000<=s<5402000))
print('  6201 new:', sorted(s for s in st if 6201000<=s<6202000)[-6:])
