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
    d.m_Script = newraw.decode('utf-8','surrogateescape') if isinstance(sc,str) else newraw
    o.save_typetree(d)
    break
open(OUT,'wb').write(env.file.save(packer='lz4'))
print('size', os.path.getsize(OUT))

env2 = UnityPy.load(OUT)
for o in env2.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    if str(getattr(d,'m_Name','')) != 'Unit': continue
    sc = d.m_Script
    raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    print('Unit len readback', len(raw), 'expect 1537268', 'match', raw == newraw)
    sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
    import delim
    t = delim.parse_table(raw, name='Unit', decode=True)
    print('decoded rows', len(t['rows']), 'reason', t['reason'][:50])
    break
