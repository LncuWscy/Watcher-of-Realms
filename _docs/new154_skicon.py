# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'
def load(nm):
    return delim.parse_table(open(os.path.join(NEW,nm+'.bytes'),'rb').read(), name=nm, decode=True)
t=load('Skill')
byid={}
for r in t['rows']:
    k=(r.get('ID'), r.get('SkillLevel'))
    byid.setdefault(r.get('ID'), r).setdefault('_n',0)
for hid in (2376,2383,2390,2434,2435,2437,2371,2366):
    rows=[r for r in t['rows'] if r.get('ID') and str(r.get('ID')).startswith(str(hid))]
    print('==', hid, 'skill rows', len(rows))
    seen=set()
    for r in rows:
        if r['ID'] in seen: continue
        seen.add(r['ID'])
        print('   ', r['ID'], 'icon', r.get('m_SkillIcon'), '| battle', r.get('m_SkillIcon_battle'),
              '| classify', r.get('m_Classify'), 'cd', r.get('m_CD'), 'power', r.get('m_PowerBase'))
        if len(seen)>=8: break
