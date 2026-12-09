# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def rows(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return []
    return delim.parse_table(open(p,'rb').read(), name=nm, decode=True)['rows'] or []
cfg=json.load(open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json',encoding='utf-8'))
uh=cfg['tables']['Unit']['hdr']; ur=cfg['tables']['Unit']['rows']
iN=uh.index('m_mName'); iID=uh.index('m_ID'); iT=uh.index('m_Type')
nm={r[iID]:r[iN] for r in ur}
o={r['m_ID']:r for r in rows(OLD,'Unit')}
print('=== old type-2 units (name / quality) ===')
for i in sorted(k for k,r in o.items() if r.get('m_Type')==2):
    print(' ', i, nm.get(i), 'q', o[i].get('m_Quality'), 'prof', o[i].get('m_Profession'))
