# -*- coding: utf-8 -*-
"""把新端新增的 552 个资源文件拷进旧端（只增不改）。"""
import os, sys, json, shutil, hashlib

OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
STAGE = r'D:\Yx\WOR\_docs\build154\StreamingAssets'

d = json.load(open(r'D:\Yx\WOR\_docs\asset_diff.json', encoding='utf-8'))
added = d['added']
print('to copy', len(added))

copied = 0; skipped = 0; bytes_total = 0; missing = []
for k in added:
    src = os.path.join(NEW, k)
    dst = os.path.join(STAGE, k)
    if not os.path.exists(src):
        missing.append(k); continue
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src):
        skipped += 1; continue
    shutil.copy2(src, dst)
    copied += 1
    bytes_total += os.path.getsize(dst)

print('copied %d, skipped %d, missing %d, %.1f MB' % (copied, skipped, len(missing), bytes_total/1048576))
if missing: print('missing', missing[:10])

# 把两个改过的 bundle 放进同一暂存目录
for f in ('Document.unity3d', 'AllLanguageCN.unity3d'):
    src = os.path.join(r'D:\Yx\WOR\_docs\build154', f)
    dst = os.path.join(STAGE, 'Document', f)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    print('staged', f, os.path.getsize(dst))
