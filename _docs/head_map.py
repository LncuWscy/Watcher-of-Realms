# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
BASE = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
env = UnityPy.load(os.path.join(BASE, 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d,'m_Name',''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
sk = delim.parse_table(tabs['Skin'], name='Skin', decode=True)
idx = {sk['dict'][i]['key'][0]: r for i, r in enumerate(sk['rows'])}
ut = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
u = {ut['dict'][i]['key'][0]: r for i, r in enumerate(ut['rows'])}
print('%-8s %-10s %-24s %-24s' % ('unit', 'skinid', 'skin.m_HeroHead', 'skin.m_HeroBust'))
for b in (2366, 2371, 2346, 2439, 2380, 2377, 2422, 2347, 2369, 2901, 2902, 2903):
    r = u.get(b) or {}
    sid = b * 1000
    s = idx.get(sid) or {}
    print('%-8d %-10d %-24s %-24s' % (b, sid, repr(s.get('m_HeroHead')), repr(s.get('m_HeroBust'))))