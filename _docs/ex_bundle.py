# -*- coding: utf-8 -*-
import sys, os, shutil
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document'
SRC = os.path.join(DOC, 'ExLanguageCN_0.unity3d')
NEW = r'D:\\Yx\\WOR\\_docs\\ex_new.bytes'
OUT = r'D:\\Yx\\WOR\\_docs\\build154\\ExLanguageCN_0.unity3d'
os.makedirs(os.path.dirname(OUT), exist_ok=True)
newraw = open(NEW,'rb').read()
env = UnityPy.load(SRC)
hit = 0
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    sc = d.m_Script
    d.m_Script = newraw.decode('utf-8','surrogateescape') if isinstance(sc,str) else newraw
    o.save_typetree(d)
    hit += 1
    break
print('replaced', hit)
data = env.file.save(packer='lz4')
open(OUT,'wb').write(data)
print('wrote', OUT, len(data))
env2 = UnityPy.load(OUT)
for o in env2.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    print('readback len', len(raw), 'match', raw == newraw)
    break