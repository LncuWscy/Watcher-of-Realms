# -*- coding: utf-8 -*-
import json, io
cfg = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
u = cfg['tables']['Unit']
h = u['hdr']
iN = h.index('m_mName'); iID = h.index('m_ID'); iT = h.index('m_Type')
print('hdr len', len(h))
targets = ('迦洛克','洛克什','骷洛维兹','Garroq','Rorkesh','Clavicus')
for r in u['rows']:
    nm = r[iN]
    if isinstance(nm, str) and any(t in nm for t in targets):
        print(r[iID], 'type', r[iT], 'name', repr(nm))