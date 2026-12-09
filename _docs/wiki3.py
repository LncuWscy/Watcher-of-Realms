# -*- coding: utf-8 -*-
import io, json
wiki = json.load(io.open(r'D:\Yx\WOR\_docs\wiki_heroes.json', encoding='utf-8'))
for h in wiki:
    n = str(h.get('name',''))
    if any(k in n for k in ('Serenity','Rorkesh','Garroq','Galloway','Amelia','Clavicus','Skeleton')):
        print(h.get('extracted_hero_id'), '|', n, '|', h.get('title'), '|', h.get('slug'))
print()
print('--- 最新 id 排序 ---')
ids = sorted(h['extracted_hero_id'] for h in wiki if isinstance(h.get('extracted_hero_id'), int))
print('max', max(ids), 'top20', ids[-20:])