# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, hero_roster as R
print('=== 修完后的可发放判定 ===')
for b in (2439, 2380, 2377, 2422, 2901, 2902, 2903, 2346, 2371, 2366):
    print('%5d type=%d growth=%-5s head=%-5s masked=%-5s grant=%-5s' % (
        b, R.unit_type(b), R.has_growth(b), R.has_head_sprite(b), R.masked(b), R.grantable(b)))
print()
print('roster', len(R.roster_base_ids()), 'grantable', len([b for b in R.roster_base_ids() if R.grantable(b)]))