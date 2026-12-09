# -*- coding: utf-8 -*-
"""删掉 2366：wiki 上没有这个英雄，客户端也没有任何模型资源，卡片必空。

证据：
  · fastidious.gg 281 个英雄里没有 2366；2369 = Serenity（瑟芮妮缇）才是骑鹿游侠
  · 我之前把 2366 误认成瑟芮妮缇（ExLanguageCN_0 里那段文案是 2369 的）
  · Art 目录里没有 unit_2366_low_h / unit_2366_high，卡片渲染不出东西
"""
import os, sys, json, io
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E, muf_rowencode as R

P = r'D:\Yx\WOR\_docs\backport154\Unit.bytes'
DROP = 2366

b = open(P, 'rb').read()
t = delim.parse_table(b, name='Unit', decode=True)
osch = delim.build_schema(delim.fields_for('Unit')[0], len(t['dict_key_types']))
onames = [s[2] for s in osch]
lay = E.parse_layout(b)
pool = list(lay['pool'])
pindex = {}
for i, s in enumerate(pool): pindex.setdefault(s, i)

rows = []
dropped = 0
for i, r in enumerate(t['rows']):
    key = list(t['dict'][i]['key'])
    if key and key[0] == DROP:
        dropped += 1
        continue
    vals = {fn: r.get(fn) for fn in onames}
    rows.append((key, R.encode_row(osch, vals, pindex)))
print('dropped', dropped, 'rows', len(t['rows']), '->', len(rows))
assert dropped == 1, 'expected exactly 1 row'
out = E.build_fresh(b, lay, rows, [], len(t['dict_key_types']))
open(P, 'wb').write(out)
print('wrote Unit.bytes', len(out))

# 清掉覆盖表里的 2366
for path in (r'D:\Yx\WOR\_docs\fastidious\hero_overrides.json',):
    d = json.load(io.open(path, encoding='utf-8'))
    if '2366' in d.get('heroes', {}):
        del d['heroes']['2366']
        json.dump(d, io.open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('removed 2366 from', os.path.basename(path))
p2 = r'D:\Yx\WOR\WOR_Offline\server\hero_localization_updates.json'
d2 = json.load(io.open(p2, encoding='utf-8'))
if '2366' in d2['tables']['Unit']:
    del d2['tables']['Unit']['2366']
    json.dump(d2, io.open(p2, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('removed 2366 from hero_localization_updates')