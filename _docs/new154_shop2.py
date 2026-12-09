# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
def keys(d,nm):
    t=delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=False)
    return [e['key'][0] for e in t['dict']]
sh=load(NEW,'Shop'); osh=load(OLD,'Shop')
print('Shop rowkeys', list(sh['rows'][0].keys())[:6])
okey={tuple(e['key']) for e in osh['dict']}
for e in sh['dict']:
    if tuple(e['key']) not in okey:
        print('  new shop key', e['key'])
print()
for nm in ('RankMatch','RankMatchType','GalleryBossBase','GalleryEquip','GalleryReward','GalleryActivityBase','GalleryScore','GalleryPermanentbase'):
    a=set(keys(OLD,nm)) if os.path.exists(os.path.join(OLD,nm+'.bytes')) else set()
    b=set(keys(NEW,nm))
    print('%-22s old=%-4d new=%-4d added=%s' % (nm, len(a), len(b), sorted(b-a)[:14]))
print()
print('=== RankMatch new rows ===')
o={r.get('m_ID') or r.get('m_RankMatchId'):r for r in load(OLD,'RankMatch')['rows']}
for r in load(NEW,'RankMatch')['rows']:
    k=r.get('m_ID') or r.get('m_RankMatchId')
    if k not in o: print('  ', {kk:vv for kk,vv in r.items() if isinstance(vv,(int,str,float)) and not kk.startswith('m_m')})
