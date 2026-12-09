# -*- coding: utf-8 -*-
import os, sys, hashlib, json
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
names = set()
for base in (OURS, NEW):
    for d in ('UI','Art'):
        p = os.path.join(base, d)
        if not os.path.isdir(p): continue
        for f in os.listdir(p):
            if f.endswith('.unity3d') and ('Loading' in f or 'loading' in f):
                names.add((d, f))
print('total loading bundles', len(names))
diff = []
same = 0
for d, f in sorted(names):
    a = os.path.join(OURS, d, f); b = os.path.join(NEW, d, f)
    if not (os.path.exists(a) and os.path.exists(b)):
        diff.append((d, f, 'missing one side')); continue
    ha = hashlib.md5(open(a,'rb').read()).hexdigest()
    hb = hashlib.md5(open(b,'rb').read()).hexdigest()
    if ha != hb: diff.append((d, f, '%d -> %d' % (os.path.getsize(a), os.path.getsize(b))))
    else: same += 1
print('same', same, 'diff', len(diff))
for x in diff: print('  ', x)