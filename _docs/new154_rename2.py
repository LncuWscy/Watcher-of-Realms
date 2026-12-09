# -*- coding: utf-8 -*-
import json, io
d = json.load(io.open(r'D:\Yx\WOR\_docs\new154\langseq.json', encoding='utf-8'))
old = dict((k,v) for k,v in d['old']); new = dict((k,v) for k,v in d['new'])
changed = [(k, old[k], new[k]) for k in new if k in old and old[k]!=new[k]]
guild = [c for c in changed if '联盟' in str(c[1]) and '公会' in str(c[2])]
print('联盟->公会 renames:', len(guild))
print('total changed values:', len(changed))
others = [c for c in changed if c not in guild]
print('other changes:', len(others))
for c in others[:40]:
    print('  %r -> %r' % (c[1], c[2]))
