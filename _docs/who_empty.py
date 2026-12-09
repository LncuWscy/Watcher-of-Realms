# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, hero_roster as R
# 图鉴里没被发出去的 = grantable False 的 type=1
print('=== type=1 但 grantable=False 的 ===')
for b in sorted(R.roster_base_ids()):
    if not R.grantable(b):
        print('%5d type=%d q=%d prof=%d head=%-5s masked=%-5s name=%r' % (
            b, R.unit_type(b), 0, 0, R.has_head_sprite(b), R.masked(b), R._units().get(b, (0,None))[1]))