# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
BASE = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
for fn in ('ExLanguageCN_0.unity3d',):
    p = os.path.join(BASE, fn)
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); nm = str(getattr(d,'m_Name',''))
        sc = d.m_Script
        raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        print(fn, nm, len(raw), raw[:20])
        lay = E.parse_layout(raw)
        print('  pool', len(lay['pool']), 'ec', lay['ec'], 'flags2', lay['flags2'])
        print('  pool[:10]', lay['pool'][:10])