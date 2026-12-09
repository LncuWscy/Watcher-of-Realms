# -*- coding: utf-8 -*-
import os, sys, hashlib
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
keys = ('BG_', 'Form_Login', 'Atlas_Login', 'LoginLoading', 'login_loading', 'Login')
diff = []; same = 0
for d in ('UI',):
    pa = os.path.join(OURS, d); pb = os.path.join(NEW, d)
    for f in sorted(os.listdir(pa)):
        if not f.endswith('.unity3d'): continue
        if not any(k in f for k in keys): continue
        a = os.path.join(pa, f); b = os.path.join(pb, f)
        if not os.path.exists(b): diff.append((f, 'only ours')); continue
        ha = hashlib.md5(open(a,'rb').read()).hexdigest()
        hb = hashlib.md5(open(b,'rb').read()).hexdigest()
        if ha != hb: diff.append((f, '%d -> %d' % (os.path.getsize(a), os.path.getsize(b))))
        else: same += 1
print('same', same, 'diff', len(diff))
for x in diff: print('  ', x)