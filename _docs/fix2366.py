# -*- coding: utf-8 -*-
"""给 2366 补名字并解除缺图拦截。

证据链：
  · ExLanguageCN_0 里有两段专属文案：伊希尔卓菈（冰法）+ 瑟芮妮缇（骑鹿游侠）
  · 瑟芮妮缇的技能「踏风贯林/森林之息/落英之蚀」是物理攻击+箭矢弹射 → 射手
  · Unit 2366 的 m_Profession = 4 = Shooter，技能图标 skill_23660..23663 对得上
  · 2347 = 伊希尔卓菈（冰法，prof 8 = Wizard），2369 = 瑟芮妮娅（prof 256 = Knight）
  ⇒ 空的那一格就是 2366 = 瑟芮妮缇 / Serenity
"""
import io, json

# 1) 名字覆盖
P = r'D:\Yx\WOR\_docs\fastidious\hero_overrides.json'
d = json.load(io.open(P, encoding='utf-8'))
d['heroes']['2366'] = {
    'name_cn': '瑟芮妮缇',
    'name_en': 'Serenity',
    'title_cn': '白银之歌游骑',
    'title_en': 'Rider of the Silver Song',
    'note': '1.6.54 转正（type2→type1）。名字与技能文案取自 ExLanguageCN_0.unity3d：'
            '瑟芮妮缇 / 英雄：瑟芮妮缇 / 瑟芮妮缇魂石；技能「踏风贯林」「森林之息」「落英之蚀」',
}
json.dump(d, io.open(P, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('override 2366 added')

# 2) 解除缺图拦截（图集里现在有 HeroHead_2366）
p = r'D:\Yx\WOR\WOR_Offline\server\hero_roster.py'
src = io.open(p, encoding='utf-8').read()
old = '''_NO_HEAD = frozenset({
    2116, 2140, 2142, 2157, 2280, 2325, 2328, 2366, 2904, 3065,
})'''
new = '''_NO_HEAD = frozenset({
    2116, 2140, 2142, 2157, 2280, 2325, 2328, 2904, 3065,
})'''
assert old in src, 'pattern missing'
io.open(p, 'w', encoding='utf-8').write(src.replace(old, new))
print('2366 removed from _NO_HEAD')