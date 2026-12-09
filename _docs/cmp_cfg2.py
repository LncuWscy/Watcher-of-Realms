# -*- coding: utf-8 -*-
import json, io
old = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
new = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469_154.json', encoding='utf-8'))
for nm in ('Unit','Item','Skill','Stage','Shop','Skin'):
    o = old['tables'][nm]; n = new['tables'][nm]
    print('===', nm, 'hdr', len(o['hdr']), '->', len(n['hdr']), 'rows', len(o['rows']), '->', len(n['rows']))
    print('  hdr tail old', o['hdr'][-2:])
    print('  hdr tail new', n['hdr'][-2:])
    print('  row0 old', o['rows'][0][:5])
    print('  row0 new', n['rows'][0][:5])
    if 'm_mName' in n['hdr']:
        i = n['hdr'].index('m_mName')
        print('  m_mName 非空 new %d/%d' % (sum(1 for r in n['rows'] if isinstance(r[i], str) and r[i]), len(n['rows'])))
    if 'm_mItemName' in n['hdr']:
        i = n['hdr'].index('m_mItemName')
        print('  m_mItemName 非空 new %d/%d' % (sum(1 for r in n['rows'] if isinstance(r[i], str) and r[i]), len(n['rows'])))