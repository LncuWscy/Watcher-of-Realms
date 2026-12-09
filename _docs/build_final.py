# -*- coding: utf-8 -*-
"""最终打包：Document.unity3d（85 张回灌表）+ AllLanguageCN.unity3d（合并语言表）。"""
import os, sys, json, shutil
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim

SRC_DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\Document.unity3d'
PATCH = r'D:\Yx\WOR\_docs\backport154'
OUTDIR = r'D:\Yx\WOR\_docs\build154'
os.makedirs(OUTDIR, exist_ok=True)

patched = {}
for f in sorted(os.listdir(PATCH)):
    if not f.endswith('.bytes'): continue
    nm = f[:-6]
    if nm == 'AllLanguageCN': continue
    patched[nm] = open(os.path.join(PATCH, f), 'rb').read()
print('table patches', len(patched))

env = UnityPy.load(SRC_DOC)
hit = 0
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    nm = str(getattr(d, 'm_Name', ''))
    if nm not in patched: continue
    sc = d.m_Script
    d.m_Script = patched[nm].decode('utf-8', 'surrogateescape') if isinstance(sc, str) else patched[nm]
    o.save_typetree(d)
    hit += 1
print('replaced in Document', hit)
out_doc = os.path.join(OUTDIR, 'Document.unity3d')
open(out_doc, 'wb').write(env.file.save(packer='lz4'))
print('Document.unity3d', os.path.getsize(out_doc))

# 语言表
SRC_LANG = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'
merged = open(os.path.join(PATCH, 'AllLanguageCN.bytes'), 'rb').read()
env2 = UnityPy.load(SRC_LANG)
for o in env2.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    sc = d.m_Script
    d.m_Script = merged.decode('utf-8', 'surrogateescape') if isinstance(sc, str) else merged
    o.save_typetree(d)
    break
out_lang = os.path.join(OUTDIR, 'AllLanguageCN.unity3d')
open(out_lang, 'wb').write(env2.file.save(packer='lz4'))
print('AllLanguageCN.unity3d', os.path.getsize(out_lang))

# 验证
env3 = UnityPy.load(out_doc)
cnt = 0
for o in env3.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d,'m_Name',''))
    if nm in ('Unit','Item','Skin','Stage','Skill','Chapter'):
        sc = d.m_Script
        raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        t = delim.parse_table(raw, name=nm, decode=True)
        print('  %-8s rows=%-6d %s' % (nm, len(t['rows'] or []), (t['reason'] or '')[:30]))
        cnt += 1
print('verified tables', cnt)
