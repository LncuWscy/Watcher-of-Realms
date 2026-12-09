# -*- coding: utf-8 -*-
import io, json, re, html
p = r'D:\Yx\WOR\_docs\wiki_heroes.html'
s = io.open(p, encoding='utf-8', errors='replace').read()
i = s.find('data-page="')
j = s.find('"', i + 11)
raw = s[i+11:j]
raw = html.unescape(raw)
print('json len', len(raw))
d = json.loads(raw)
props = d.get('props') or {}
print('props keys', list(props)[:20])
for k, v in props.items():
    if isinstance(v, list):
        print(k, 'list', len(v), json.dumps(v[0], ensure_ascii=False)[:200] if v else '')
    elif isinstance(v, dict):
        print(k, 'dict keys', list(v)[:10])