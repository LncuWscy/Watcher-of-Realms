# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, hero_roster as R
print('=== 图鉴里的可发放判定 ===')
for b in (2901,2902,2903,2904,2905,2906,2377,2380,2422,2439,2347,2369,2366):
    print('%5d type=%d growth=%-5s head=%-5s masked=%-5s grant=%-5s' % (
        b, R.unit_type(b), R.has_growth(b), R.has_head_sprite(b), R.masked(b), R.grantable(b)))
print()
print('=== _NO_HEAD 名单 ===')
print(sorted(R._NO_HEAD))
print()
print('=== override 覆盖表 ===')
ov = R.overrides()
print('keys', sorted(ov)[:20])
for b in (2347, 2369, 2377, 2380, 2422, 2439, 2901, 2902, 2903):
    print(' ', b, ov.get(b))