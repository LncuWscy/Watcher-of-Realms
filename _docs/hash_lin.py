# -*- coding: utf-8 -*-
import json, io
M = 0xFFFFFFFF
pairs = json.load(io.open(r'D:\Yx\WOR\_docs\key_hash_pairs.json', encoding='utf-8'))
d = dict(pairs)
# 找差值成对：key 只差末位数字时 hash 也差同量 -> 说明是"末尾字符线性"
import re
groups = {}
for k, v in pairs:
    m = re.match(r'^(.*_)(\d+)$', k)
    if m: groups.setdefault(m.group(1), []).append((int(m.group(2)), v))
for pref, lst in groups.items():
    if len(lst) < 4: continue
    lst.sort()
    diffs = [(lst[i+1][0]-lst[i][0], lst[i+1][1]-lst[i][1]) for i in range(len(lst)-1)]
    same = all(a == b for a, b in diffs)
    if same:
        print('LINEAR', pref, diffs[:4], 'n=%d' % len(lst))
