# -*- coding: utf-8 -*-
import os, shutil, hashlib
DOC = r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document'
src = os.path.join(DOC, 'ExLanguageCN_0.unity3d')
bak = src + '.bak154ex'
new = r'D:\\Yx\\WOR\\_docs\\build154\\ExLanguageCN_0.unity3d'
if not os.path.exists(bak):
    shutil.copy2(src, bak); print('backup', bak)
shutil.copy2(new, src)
print('installed', src, os.path.getsize(src))
print('sha', hashlib.sha256(open(src,'rb').read()).hexdigest()[:16])