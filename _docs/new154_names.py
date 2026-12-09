# -*- coding: utf-8 -*-
import json, io, re
d = json.load(io.open(r'D:\Yx\WOR\_docs\new154\langseq.json', encoding='utf-8'))
old = dict((k,v) for k,v in d['old'])
new = dict((k,v) for k,v in d['new'])
newonly = [(k,v) for k,v in new.items() if k not in old]
print('new-only values', len(newonly))
# short pure-Chinese strings, 2-6 chars, unique
names = [(k,v) for k,v in newonly if isinstance(v,str) and 2 <= len(v) <= 6 and re.fullmatch(r'[\u4e00-\u9fff·]{2,6}', v)]
print('name-like', len(names))
# count duplicates
from collections import Counter
c = Counter(v for k,v in names)
uniq = [(k,v) for k,v in names if c[v]==1]
print('unique name-like', len(uniq))
for k,v in uniq[:200]:
    print(v, end='  ')
print()
