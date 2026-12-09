# -*- coding: utf-8 -*-
import os
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\UI'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\UI'
print('--- OURS 有、NEW 没有的 UI 包 ---')
a = set(f for f in os.listdir(OURS) if f.endswith('.unity3d'))
b = set(f for f in os.listdir(NEW) if f.endswith('.unity3d'))
for f in sorted(a - b):
    print('  ', f)
print()
print('--- NEW 有、OURS 没有的 UI 包 ---')
for f in sorted(b - a):
    print('  ', f)