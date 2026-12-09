# -*- coding: utf-8 -*-
import json, io
old = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
new = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469_154.json', encoding='utf-8'))
for nm in ('Unit','Item','Skin','Skill'):
    o = old['tables'][nm]; n = new['tables'][nm]
    print('===', nm)
    print('  old row0', o['rows'][0][:5])
    print('  new row0', n['rows'][0][:5])
    # 名字列
    i = n['hdr'].index('m_mName') if 'm_mName' in n['hdr'] else None
    if i is not None:
        named = sum(1 for r in n['rows'] if isinstance(r[i], str) and r[i])
        print('  m_mName 非空行数 new=%d / %d' % (named, len(n['rows'])))
    i2 = o['hdr'].index('m_mName') if 'm_mName' in o['hdr'] else None
    if i2 is not None:
        named = sum(1 for r in o['rows'] if isinstance(r[i2], str) and r[i2])
        print('  m_mName 非空行数 old=%d / %d' % (named, len(o['rows'])))
