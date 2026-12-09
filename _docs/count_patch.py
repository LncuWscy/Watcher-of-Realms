# -*- coding: utf-8 -*-
import io, re
s = io.open(r'D:\Yx\WOR\_tools\hero4_display_patch.lua', encoding='utf-8').read()
def sect(name):
    i = s.find('local %s={' % name)
    j = s.find('\n      }', i)
    return s[i:j]
u = sect('unitRows'); it = sect('itemRows'); sk = sect('skillRows')
print('unitRows entries', len(re.findall(r'\[\d+\]=\{', u)))
print('itemRows entries', len(re.findall(r'\[\d+\]=\{', it)))
print('skillRows entries', len(re.findall(r'\[\d+\]=\{', sk)))
print('awak entries', len(re.findall(r'awakRows\["', s)))
print('total fields', len(re.findall(r'\["m_m\w+"\]="', s)))
