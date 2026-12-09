# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
env = UnityPy.load(os.path.join(SA, 'Document', 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
sk = delim.parse_table(tabs['Skin'], name='Skin', decode=True)
skidx = {sk['dict'][i]['key'][0]: r for i, r in enumerate(sk['rows'])}
ut = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
u = {ut['dict'][i]['key'][0]: r for i, r in enumerate(ut['rows'])}
for b in (2347, 2369, 2366, 2346, 2371):
    r = u.get(b) or {}
    print('===', b, 'skinId', r.get('m_SkinId'), 'allskin', r.get('m_HeroAllSkin'), 'advskin', r.get('m_HeroAdvancedSkin'))
    for s in [r.get('m_SkinId')] + list(r.get('m_HeroAllSkin') or []) + [b*1000]:
        if not s: continue
        row = skidx.get(s)
        if row: print('    skin', s, 'head', row.get('m_HeroHead'), 'bust', row.get('m_HeroBust'), 'model', row.get('m_Lmodel'))