# -*- coding: utf-8 -*-
import json, io
d = json.load(io.open(r'D:\Yx\WOR\_docs\new154\langseq.json', encoding='utf-8'))
old = dict((k,v) for k,v in d['old']); new = dict((k,v) for k,v in d['new'])
changed = [(k, old[k], new[k]) for k in new if k in old and old[k]!=new[k]]
print('changed values', len(changed))
short = [c for c in changed if isinstance(c[1],str) and isinstance(c[2],str) and len(c[1])<=12 and len(c[2])<=12]
print('short changes', len(short))
for k,a,b in short[:80]:
    print('  %r -> %r' % (a,b))
