# -*- coding: utf-8 -*-
import json, io
p = r'D:\Yx\WOR\WOR_Offline\server\cfg469.json'
d = json.load(io.open(p, encoding='utf-8'))
print('top keys', list(d.keys()))
print('meta', json.dumps(d.get('meta'), ensure_ascii=False)[:600])
t = d['tables']
print('tables', len(t), sorted(t.keys()))
for name in ('Unit','Item'):
    tb = t[name]
    print(name, 'hdr', len(tb['hdr']), 'rows', len(tb['rows']))
    print('  hdr[:8]', tb['hdr'][:8])
    print('  row0[:8]', tb['rows'][0][:8])
