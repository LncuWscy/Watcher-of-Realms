# -*- coding: utf-8 -*-
import json, collections
pairs = [(int(a), b, int(c)) for a,b,c in json.load(open(r'D:\Yx\WOR\_docs\new154\pairs.json', encoding='utf-8'))]
grp = [(u,n,k) for u,n,k in pairs if 6700 <= u <= 6710]
for u,n,k in sorted(grp):
    print(u, k, hex(k), 'xor', hex(k ^ u), 'minus', k-u, 'plus', k+u)
print()
c = collections.Counter(k ^ u for u,n,k in pairs)
print('top xor bases', [(hex(b),n) for b,n in c.most_common(8)])
print()
# verify each candidate base covers all pairs with that base
for b,n in c.most_common(8):
    covered = [(u,nm) for u,nm,k in pairs if (k ^ u) == b]
    print(hex(b), n, covered[:4])
