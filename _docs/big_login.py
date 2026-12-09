# -*- coding: utf-8 -*-
import os, sys, hashlib
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
# 你截图里的过场是「正在为您构建泰亚魔幻大陆」+ 那张龙图，
# 先按文件名找带 Login / Loading 背景的大图，看哪张图在两端不一样
for base, tag in ((OURS,'OURS'), (NEW,'NEW')):
    print('===', tag)
    p = os.path.join(base, 'UI')
    for f in sorted(os.listdir(p)):
        if not f.endswith('.unity3d'): continue
        sz = os.path.getsize(os.path.join(p, f))
        if sz > 600000 and ('Login' in f or 'Loading' in f or 'loading' in f):
            print('   %-40s %d' % (f, sz))