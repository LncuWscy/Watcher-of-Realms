# -*- coding: utf-8 -*-
import os, sys
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
for tag, base in (('OURS', OURS), ('NEW', NEW)):
    hits = []
    for d in ('UI','Art','Scenes'):
        p = os.path.join(base, d)
        if not os.path.isdir(p): continue
        for root, _, fs in os.walk(p):
            for f in fs:
                fl = f.lower()
                if 'loading' in fl and f.endswith('.unity3d'):
                    hits.append(os.path.join(root, f).replace(base + os.sep, ''))
    print('===', tag, len(hits))
    for h in sorted(hits)[:40]: print('   ', h)