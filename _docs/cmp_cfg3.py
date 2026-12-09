# -*- coding: utf-8 -*-
import json, io
old = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
new = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469_154.json', encoding='utf-8'))
for nm in ('Unit','Item','Skill','StageWave','Skin','Stage'):
    o = old['tables'][nm]; n = new['tables'][nm]
    print('===', nm, 'rows', len(o['rows']), '->', len(n['rows']), 'hdr', len(o['hdr']), '->', len(n['hdr']))
    print('  row0 old', o['rows'][0][:6])
    print('  row0 new', n['rows'][0][:6])
    # 主键是否连续
    k0 = [r[0] for r in n['rows'][:5]]
    print('  first keys', k0)
    for col in ('m_mName','m_mItemName','m_mSkinName','m_mSkillName'):
        if col in n['hdr']:
            i = n['hdr'].index(col)
            c = sum(1 for r in n['rows'] if isinstance(r[i], str) and r[i])
            print('  %s 非空 %d/%d' % (col, c, len(n['rows'])))
    # 新英雄在不在
    if nm == 'Unit':
        ids = {r[0] for r in n['rows']}
        print('  权游', [i for i in (2336,2337,2338,2339,2340,2341) if i in ids])
        print('  新英雄', [i for i in (2376,2383,2390,2434,2435,2437) if i in ids])