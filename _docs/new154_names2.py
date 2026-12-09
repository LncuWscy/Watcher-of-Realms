# -*- coding: utf-8 -*-
import json, io
d = json.load(io.open(r'D:\Yx\WOR\_docs\new154\langseq.json', encoding='utf-8'))
old = set(v for k,v in d['old'])
newonly = sorted(set(v for k,v in d['new'] if v not in old and isinstance(v,str)))
for kw in ('骷髅','回廊','厄瑞波斯','星界','机魂','泰坦','形态','溯魂','烬火','雪颂','小骷髅'):
    hits=[v for v in newonly if kw in v and len(v)<=40]
    print('##', kw, len(hits))
    for h in hits[:8]: print('    ', h)
