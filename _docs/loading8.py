# -*- coding: utf-8 -*-
import os, sys
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
for base in (OURS,):
    for d in ('UI','Art'):
        p = os.path.join(base, d)
        for f in sorted(os.listdir(p)):
            if f.endswith('.unity3d') and any(k in f for k in ('Login','login','Loading','loading','BG_')):
                print(d, f, os.path.getsize(os.path.join(p, f)))