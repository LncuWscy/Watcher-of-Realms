# -*- coding: utf-8 -*-
"""把 build154 整理成与 StreamingAssets 同构的干净暂存树。"""
import os, sys, json, shutil

BASE = r'D:\Yx\WOR\_docs\build154'
STAGE = os.path.join(BASE, 'StreamingAssets')
FINAL = os.path.join(BASE, '_tree')

if os.path.isdir(FINAL):
    shutil.rmtree(FINAL)
os.makedirs(FINAL)

moved = 0
for dirpath, _, filenames in os.walk(STAGE):
    for fn in filenames:
        src = os.path.join(dirpath, fn)
        rel = os.path.relpath(src, STAGE)
        dst = os.path.join(FINAL, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
        moved += 1
print('moved from StreamingAssets', moved)

# 两个 bundle 归位到 Document/
for f in ('Document.unity3d', 'AllLanguageCN.unity3d'):
    src = os.path.join(BASE, f)
    if os.path.exists(src):
        dst = os.path.join(FINAL, 'Document', f)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
        print('placed', f)

total = sum(len(fs) for _, _, fs in os.walk(FINAL))
print('final tree files', total)
for d in sorted(os.listdir(FINAL)):
    p = os.path.join(FINAL, d)
    if os.path.isdir(p):
        n = sum(len(fs) for _, _, fs in os.walk(p))
        sz = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(p) for f in fs)
        print('  %-16s %4d files  %7.1f MB' % (d, n, sz/1048576))
