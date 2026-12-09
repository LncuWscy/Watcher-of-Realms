# -*- coding: utf-8 -*-
import io, re
p = r'D:\Yx\WOR\_tools\global54_localization.lua'
src = io.open(p, encoding='utf-8', errors='ignore').read()
print(src[:600].replace(chr(10), ' | '))
print('...')
print(src[-400:].replace(chr(10), ' | '))