# -*- coding: utf-8 -*-
"""测试：能否用 UnityPy 把改过的 TextAsset 写回 Document.unity3d。"""
import os, sys, io
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

SRC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\Document.unity3d'
OUT = r'D:\Yx\WOR\_docs\bundle_test\Document.unity3d'
os.makedirs(os.path.dirname(OUT), exist_ok=True)

env = UnityPy.load(SRC)
print('objects', sum(1 for _ in env.objects))
target = None
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    if str(getattr(d, 'm_Name', '')) == 'Unit':
        target = (o, d); break
print('found Unit', bool(target))
o, d = target
sc = d.m_Script
raw = sc.encode('utf-8','surrogateescape') if isinstance(sc, str) else bytes(sc)
print('Unit raw len', len(raw), raw[:12])
newraw = open(r'D:\Yx\WOR\_docs\backport154\Unit.bytes','rb').read()
print('backported len', len(newraw))
d.m_Script = newraw.decode('latin-1') if isinstance(sc, str) else newraw
o.save_typetree(d) if hasattr(o, 'save_typetree') else None
with open(OUT, 'wb') as fh:
    fh.write(env.file.save())
print('wrote', OUT, os.path.getsize(OUT))
