# -*- coding: utf-8 -*-
import json, io
d = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\hero_localization_updates.json', encoding='utf-8'))
u = d['tables']['Unit']
for k in ('2347','2369','2366'):
    v = u.get(k)
    if not v: print(k, 'absent'); continue
    print(k, {kk: vv for kk, vv in v.items() if kk in ('m_mName','m_mHeroDesignation','m_mFeature')})
print()
print('source', d.get('source')[:200])