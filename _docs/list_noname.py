# -*- coding: utf-8 -*-
import json, io, os
cfg = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
u = cfg['tables']['Unit']; h = u['hdr']
iN=h.index('m_mName'); iID=h.index('m_ID'); iT=h.index('m_Type'); iQ=h.index('m_Quality')
iP=h.index('m_Profession'); iC=h.index('m_Camp')
print('--- type=1 且名字为空/星号的 ---')
for r in u['rows']:
    t=r[iT]; nm=r[iN]
    if t != 1: continue
    bad = (not isinstance(nm,str)) or (not nm.strip()) or set(nm.strip())=={'*'}
    if bad:
        print(' ', r[iID], 'q', r[iQ], 'prof', r[iP], 'camp', r[iC], 'name', repr(nm))
print()
print('--- 2901..2906 ---')
for r in u['rows']:
    if r[iID] in (2901,2902,2903,2904,2905,2906):
        print(' ', r[iID], 'type', r[iT], 'q', r[iQ], 'prof', r[iP], 'name', repr(r[iN]))