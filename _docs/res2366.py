# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
# 找 2366 的模型/立绘资源
for tag, base in (('NEW', NEW), ('OURS', OURS)):
    hits = []
    for d in ('Art','AutoGen','UI','Videos','Animations'):
        p = os.path.join(base, d)
        if not os.path.isdir(p): continue
        for root, _, fs in os.walk(p):
            for f in fs:
                if '2366' in f: hits.append(os.path.join(root, f).replace(base + os.sep, ''))
    print('===', tag, len(hits))
    for h in sorted(hits)[:20]: print('  ', h)