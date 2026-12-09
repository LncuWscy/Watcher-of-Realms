# -*- coding: utf-8 -*-
import io
# 2366 在客户端没有任何模型资源（unit_2366_low_h 不存在），卡片必空。
# 按用户要求：解决不了就删掉，不让它出现在图鉴里。
p = r'D:\Yx\WOR\WOR_Offline\server\hero_roster.py'
src = io.open(p, encoding='utf-8').read()
old = '''_NO_HEAD = frozenset({
    2116, 2140, 2142, 2157, 2280, 2325, 2328, 2904, 3065,
})'''
new = '''_NO_HEAD = frozenset({
    2116, 2140, 2142, 2157, 2280, 2325, 2328, 2366, 2904, 3065,
})'''
assert old in src
io.open(p, 'w', encoding='utf-8').write(src.replace(old, new))
print('2366 重新挡掉（无模型资源，卡片必空）')