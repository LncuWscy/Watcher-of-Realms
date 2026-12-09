# -*- coding: utf-8 -*-
import io, json, html, os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
s = io.open(r'D:\Yx\WOR\_docs\wiki_heroes.html', encoding='utf-8', errors='replace').read()
i = s.find('data-page="'); j = s.find('"', i + 11)
d = json.loads(html.unescape(s[i+11:j]))
heroes = d['props']['heroes']
print('wiki heroes', len(heroes))
print('sample', json.dumps(heroes[0], ensure_ascii=False)[:300])
wiki = {}
for h in heroes:
    wiki[str(h.get('name'))] = h
json.dump(heroes, io.open(r'D:\Yx\WOR\_docs\wiki_heroes.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)
print('saved')
# 我们这边 type=1 的英雄英文名（从覆盖表 + 语言表推）