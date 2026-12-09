# -*- coding: utf-8 -*-
import os, sys, hashlib
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
# 你截图那张「龙 + 四个人」的图，找名字带 Dragon / BG_ 的大图
cand = []
for tag, base in (('OURS', OURS), ('NEW', NEW)):
    p = os.path.join(base, 'UI')
    for f in sorted(os.listdir(p)):
        if not f.endswith('.unity3d'): continue
        if any(k in f for k in ('Dragon','dragon','BG_')):
            cand.append((tag, f, os.path.getsize(os.path.join(p, f))))
for c in cand: print(c)