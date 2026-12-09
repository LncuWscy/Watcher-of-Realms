import json, io
d = json.load(io.open(r'D:\Yx\WOR\_docs\fastidious\hero_overrides.json', encoding='utf-8'))
for hid, h in d['heroes'].items():
    print('===', hid, h.get('name_cn'), h.get('title_cn'), 'skills:', len(h.get('skills') or {}))
    for sid, s in (h.get('skills') or {}).items():
        print('   ', sid, s.get('name'), '|', (s.get('desc') or '')[:50])
