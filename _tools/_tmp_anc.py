# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import gacha

pools = gacha.pools()
# 找「远古召唤」
for pid, v in pools.items():
    if (v.get('name') or '') == '远古召唤':
        print("pool", pid, v.get('name'))
        print("  cost:", v.get('cost'), " currency:", v.get('currency'))
        print("  pool_type:", v.get('pool_type'))
        heroes = v.get('heroes') or []
        print("  heroes:", len(heroes))
        for h in heroes[:30]:
            print("     ", h)
        print()
