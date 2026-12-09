# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg
rows = hero_cfg._rows('Lottery')
print("字段全表:", sorted(rows[0].keys()))
print()
# 用 m_ID
from collections import Counter
ids = Counter()
for r in rows:
    ids[r.get('m_ID')] += 1
print("不同 m_ID 数:", len(ids))
for k, v in sorted(ids.items(), key=lambda x: str(x[0]))[:20]:
    print("  m_ID=%-8s 行数 %d" % (k, v))
print()
r = rows[0]
print("样例行:")
for k, v in r.items():
    if v not in (None, '', 0, '0', [], '[]'):
        print("   %-26s %r" % (k, v))
