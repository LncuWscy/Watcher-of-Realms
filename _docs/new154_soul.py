# -*- coding: utf-8 -*-
import json, io, re
d = json.load(io.open(r'D:\Yx\WOR\_docs\new154\langseq.json', encoding='utf-8'))
old = set(v for k,v in d['old'])
newonly = [(k,v) for k,v in d['new'] if v not in old]
for kw in ('魂石','之挽歌','游骑','神烬','晶骸','白银','烬灭','冰焰','寒霜','银辉','古银'):
    hits = sorted(set(v for _,v in newonly if isinstance(v,str) and kw in v and len(v)<20))
    print('##', kw, hits[:12])
