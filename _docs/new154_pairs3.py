# -*- coding: utf-8 -*-
import json, collections
pairs = json.load(open(r'D:\Yx\WOR\_docs\new154\pairs.json', encoding='utf-8'))
pairs = [(int(a), b, int(c)) for a,b,c in pairs]
c = collections.Counter()
for a,b,k in pairs:
    c[k-a] += 1
print('top c=key-id:')
for v,n in c.most_common(10):
    print('  c=%d (%s) count=%d' % (v, hex(v), n))
base = c.most_common(1)[0][0]
ok = [p for p in pairs if p[2]-p[0]==base]
print('pairs matching dominant c:', len(ok), 'of', len(pairs))
print('sample', ok[:5])
bad = [p for p in pairs if p[2]-p[0]!=base]
print('non-matching sample', bad[:10])
