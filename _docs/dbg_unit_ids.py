# -*- coding: utf-8 -*-
import json, io
new = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469_154.json', encoding='utf-8'))
u = new['tables']['Unit']
rows = u['rows']
none_rows = [i for i, r in enumerate(rows) if r[0] is None]
print('rows', len(rows), 'with None key', len(none_rows), none_rows[:10])
ids = [r[0] for r in rows if r[0] is not None]
print('int keys', len(ids))
print('2376?', 2376 in ids, '2346?', 2346 in ids)
print('sample none row', rows[none_rows[0]][:8] if none_rows else None)
print('hdr', u['hdr'][:6])