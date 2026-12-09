# -*- coding: utf-8 -*-
import os, shutil, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document'
SRC = os.path.join(DOC, 'ExLanguageCN_0.unity3d')
BAK = SRC + '.bak154ex'
newraw = open(r'D:\\Yx\\WOR\\_docs\\ex_new.bytes','rb').read()
# 从备份重建 bundle（避免二次嵌套）
env = UnityPy.load(BAK)
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    d.m_Script = newraw.decode('utf-8','surrogateescape') if isinstance(sc,str) else newraw
    o.save_typetree(d)
    break
data = env.file.save(packer='lz4')
tmp = r'D:\\Yx\\WOR\\_docs\\build154\\ExLanguageCN_0.unity3d'
open(tmp,'wb').write(data)
env2 = UnityPy.load(tmp)
for o in env2.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    print('bundle readback', len(raw), 'match', raw == newraw)
    break
shutil.copy2(tmp, SRC)
print('installed size', os.path.getsize(SRC))