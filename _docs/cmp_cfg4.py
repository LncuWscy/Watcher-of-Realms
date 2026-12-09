# -*- coding: utf-8 -*-
import json, io
new = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469_154.json', encoding='utf-8'))
for nm in ('Unit','Item','Skill','Stage','StageWave','Skin','Shop'):
    t = new['tables'][nm]
    rows = t['rows']
    nk = len(rows[0]) - len(t['hdr']) + len(t['hdr'])  # noop
    keys = [r[0] for r in rows]
    none = sum(1 for k in keys if k is None)
    print('%-12s rows=%-6d hdr=%-3d keyNone=%d' % (nm, len(rows), len(t['hdr']), none))
    if nm == 'Unit':
        ids = set(k for k in keys if k is not None)
        print('   2376?', 2376 in ids, '2383?', 2383 in ids, '2390?', 2390 in ids, '2434?', 2434 in ids)
        print('   权游', [i for i in (2336,2337,2338,2339,2340,2341) if i in ids])
        i = t['hdr'].index('m_mName')
        print('   m_mName 非空', sum(1 for r in rows if isinstance(r[i], str) and r[i]))
        print('   row0', rows[0][:6])
    if nm == 'Skill':
        print('   row0', rows[0][:6])
    if nm == 'StageWave':
        print('   hdr extra', t['hdr'][34:])