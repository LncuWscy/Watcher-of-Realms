# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
# 2369 的立绘/资源名
for d in ('UI','Art','Animations','Audio'):
    p = os.path.join(SA, d)
    if not os.path.isdir(p): continue
    hits = []
    for root, _, fs in os.walk(p):
        for f in fs:
            if '2369' in f: hits.append(f)
    if hits:
        print('===', d, len(hits))
        for h in sorted(set(hits))[:15]: print('   ', h)