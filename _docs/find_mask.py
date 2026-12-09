# -*- coding: utf-8 -*-
import sys, os, struct
sys.path.insert(0, r'D:\\Yx\\WOR\\WOR_Offline\\server')
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document'
env = UnityPy.load(os.path.join(DOC,'Document.unity3d'))
hits = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d,'m_Name',''))
    sc = d.m_Script
    b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    n = b.count(b'******')
    if n: hits[nm] = n
print('tables containing ******:')
for k,v in sorted(hits.items(), key=lambda x:-x[1])[:20]: print('  %-24s %d' % (k,v))
# 语言表
for nm in ('AllLanguageCN','AllLanguageEN','ExLanguageCN_0'):
    p = os.path.join(DOC, nm + '.unity3d')
    e2 = UnityPy.load(p)
    for o in e2.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        print('%-16s ****** count = %d' % (nm, b.count(b'******')))
        break