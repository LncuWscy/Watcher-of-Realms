# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
B = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'
env = UnityPy.load(B)
from collections import Counter
c = Counter()
for o in env.objects:
    c[o.type.name] += 1
print(dict(c))
n=0
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d=o.read()
    nm=str(getattr(d,'m_Name','') or '')
    sc=getattr(d,'m_Script',None)
    raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    print('TA', nm, len(raw), raw[:80])
    n+=1
    if n>12: break
