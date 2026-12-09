# -*- coding: utf-8 -*-
import json, io, re, collections
d = json.load(io.open(r'D:\Yx\WOR\_docs\new154\langseq.json', encoding='utf-8'))
old = set(v for k,v in d['old'])
new = [(k,v) for k,v in d['new']]
newonly = [(k,v) for k,v in new if v not in old]
print('new-only values', len(newonly))
kw = ['骷髅','源质','溯魂','形态','神器','主题','扫荡','回廊','公会战','巅峰','烬火','雪颂','缚纹','深海','蛇神','吞界','斩首','厄蛊','冥仆','拉弥尔','瓦尔基拉','波鲁特','亡眼','噩梦鳗','阿塔瑞斯','加德里安','天翼']
for k in kw:
    hits = sorted(set(v for _,v in newonly if isinstance(v,str) and k in v))
    if hits:
        print('##', k, len(hits))
        for h in hits[:14]: print('   ', h)
