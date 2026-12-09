# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim

BUNDLE = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\Document.unity3d'
OUT = r'D:\Yx\WOR\_docs\new154\muf'
os.makedirs(OUT, exist_ok=True)
print('bundle', BUNDLE, os.path.getsize(BUNDLE))
out = delim.load_bundle(BUNDLE, OUT)
print('tables', len(out))
