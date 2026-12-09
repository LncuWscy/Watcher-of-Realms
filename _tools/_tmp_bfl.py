# -*- coding: utf-8 -*-
"""查 hero_growth / hero_roster 里的英雄显示名，找「白夫人」。"""
import sys, os, json, glob
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")

# 全局搜「白夫人」
roots = [r"D:\Yx\WOR\_docs", r"D:\Yx\WOR\WOR_Offline\server"]
kw = "白夫人"
found = []
for root in roots:
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if not fn.endswith(('.json', '.lua', '.py', '.txt')):
                continue
            p = os.path.join(dp, fn)
            try:
                if os.path.getsize(p) > 30 * 1024 * 1024:
                    continue
                b = open(p, 'rb').read()
            except OSError:
                continue
            if kw.encode('utf-8') in b:
                found.append(p)
print("命中文件数:", len(found))
for f in found[:10]:
    print("   ", f)
