# -*- coding: utf-8 -*-
"""把 backport154 里的所有 .bytes 写回 Document.unity3d。"""
import os, sys, json, shutil
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

SRC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\Document.unity3d'
PATCH = r'D:\Yx\WOR\_docs\backport154'
OUT = r'D:\Yx\WOR\_docs\bundle_test\Document.unity3d'

patched = {}
for f in sorted(os.listdir(PATCH)):
    if not f.endswith('.bytes'): continue
    patched[f[:-6]] = open(os.path.join(PATCH, f), 'rb').read()
print('patched tables', len(patched))

env = UnityPy.load(SRC)
hit = 0; miss = []
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    nm = str(getattr(d, 'm_Name', ''))
    if nm not in patched: continue
    sc = d.m_Script
    d.m_Script = patched[nm].decode('utf-8', 'surrogateescape') if isinstance(sc, str) else patched[nm]
    o.save_typetree(d)
    hit += 1
print('replaced', hit)
for nm in patched:
    pass
data = env.file.save(packer='lz4')
os.makedirs(os.path.dirname(OUT), exist_ok=True)
open(OUT, 'wb').write(data)
print('wrote', OUT, len(data))

# verify
env2 = UnityPy.load(OUT)
ok = bad = 0
for o in env2.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    nm = str(getattr(d, 'm_Name', ''))
    if nm not in patched: continue
    sc = d.m_Script
    raw = sc.encode('utf-8', 'surrogateescape') if isinstance(sc, str) else bytes(sc)
    if raw == patched[nm]: ok += 1
    else: bad += 1; print('  MISMATCH', nm, len(raw), len(patched[nm]))
print('verify ok=%d bad=%d' % (ok, bad))
