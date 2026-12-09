# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SRC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\Document.unity3d'
OUT = r'D:\Yx\WOR\_docs\bundle_test\Document.unity3d'
env = UnityPy.load(SRC)
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    if str(getattr(d,'m_Name','')) != 'Unit': continue
    newraw = open(r'D:\Yx\WOR\_docs\backport154\Unit.bytes','rb').read()
    sc = d.m_Script
    d.m_Script = newraw.decode('latin-1') if isinstance(sc,str) else newraw
    o.save_typetree(d)
    break
import inspect
print('save sig:', inspect.signature(env.file.save))
try:
    data = env.file.save(packer='lz4')
except TypeError as e:
    print('packer kw fail', e)
    data = env.file.save()
open(OUT,'wb').write(data)
print('size', len(data), 'orig', os.path.getsize(SRC))
