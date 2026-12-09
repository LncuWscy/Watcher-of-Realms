# -*- coding: utf-8 -*-
import json, io
P = r'D:\Yx\WOR\WOR_Offline\server\hero_localization_updates.json'
d = json.load(io.open(P, encoding='utf-8'))
u = d['tables']['Unit']
u['2366'] = {
    'm_mName': '瑟芮妮缇',
    'm_mHeroDesignation': '白银之歌游骑',
    'm_mFeature': '再没有一个过客，能从她的注视下悄然溜过。',
}
json.dump(d, io.open(P, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('added 2366 to hero_localization_updates')

# 同时给 2347 补称号核对
print('2347', u.get('2347'))
print('2369', u.get('2369'))