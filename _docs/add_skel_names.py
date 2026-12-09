# -*- coding: utf-8 -*-
import json, io, os
# 给 2901/2902/2903 补名字到 hero_overrides.json
P = r'D:\Yx\WOR\_docs\fastidious\hero_overrides.json'
d = json.load(io.open(P, encoding='utf-8'))
h = d['heroes']
print('before', sorted(h))
# 2901/2902/2903 是 3/4/5 星的骷髅战士，从 Skin 行可知头像分别是 HeroHead_2901/2902/2903
# 名字取自语言表：'骷髅战士' / '重装骷髅战士' / '骷髅勇士'（按星级递增）
h['2901'] = {
    'name_cn': '骷髅战士', 'name_en': 'Skeleton Fighter',
    'title_cn': '小骷髅', 'title_en': 'Little Skeleton',
    'note': '1.6.54 小骷髅玩法的新手单位，3 星；客户端文本里 m_mName 为 ******，名字取自 AllLanguageCN 的 Skeleton Fighter'
}
h['2902'] = {
    'name_cn': '重装骷髅战士', 'name_en': 'Heavy Skeleton Fighter',
    'title_cn': '小骷髅', 'title_en': 'Little Skeleton',
    'note': '4 星；名字取自 AllLanguageCN 的 Heavy Skeleton Fighter'
}
h['2903'] = {
    'name_cn': '骷髅勇士', 'name_en': 'Skeleton Warrior',
    'title_cn': '小骷髅', 'title_en': 'Little Skeleton',
    'note': '5 星；名字取自 AllLanguageCN 的 Skeleton Warrior'
}
json.dump(d, io.open(P, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('after', sorted(h))