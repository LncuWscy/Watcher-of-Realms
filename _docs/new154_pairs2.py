# -*- coding: utf-8 -*-
import json
pairs = json.load(open(r'D:\Yx\WOR\_docs\new154\pairs.json', encoding='utf-8'))
pairs = [(int(a), b, int(c)) for a,b,c in pairs]
pairs.sort()
print('n', len(pairs))
prev = None
for a,b,c in pairs[:25]:
    d = '' if prev is None else (' d=%d' % (c-prev))
    print(a, b, c, hex(c), d)
    prev = c
print('--- sorted by key ---')
byk = sorted(pairs, key=lambda x:x[2])
for a,b,c in byk[:15]:
    print(c, hex(c), a, b)
