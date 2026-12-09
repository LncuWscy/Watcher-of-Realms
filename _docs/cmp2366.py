# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
print('=== 2366 vs 2369 资源完整度 ===')
for d in ('Art','UI','Audio','Videos'):
    p = os.path.join(SA, d)
    if not os.path.isdir(p): continue
    for tag in ('2366','2369'):
        hits = []
        for root, _, fs in os.walk(p):
            for f in fs:
                if tag in f: hits.append(f)
        print('%-6s %-6s %d %s' % (d, tag, len(hits), sorted(set(hits))[:6]))