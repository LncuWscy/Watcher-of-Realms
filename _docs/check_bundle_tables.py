# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\Document.unity3d'
env = UnityPy.load(SA)
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d,'m_Name',''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
print('tables', len(tabs))
orig = r'D:\Yx\WOR\_docs\muf.bak-pre154\ShowMessage.bytes'
cur = tabs.get('ShowMessage')
print('ShowMessage in bundle', cur is not None)
if cur is not None:
    print('  bundle len', len(cur), 'orig len', os.path.getsize(orig), 'identical', cur == open(orig,'rb').read())
for nm in ('MultiLanguage','Nationality','CommonText'):
    c = tabs.get(nm)
    o2 = open(os.path.join(r'D:\Yx\WOR\_docs\muf.bak-pre154', nm + '.bytes'),'rb').read()
    print('%-16s identical=%s len %d vs %d' % (nm, c == o2 if c else False, len(c) if c else -1, len(o2)))