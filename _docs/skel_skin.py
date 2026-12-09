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
print('--- 2901..2906 的 Skin 行 ---')
for sid in (2901000,2901100,2902000,2902100,2903000,2903100,2904000,2905000,2906000):
    r = idx.get(sid)
    if r: print(sid, 'skinid', r.get('m_ID'), 'type', r.get('m_SkinType'), 'head', r.get('m_HeroHead'), 'bust', r.get('m_HeroBust'), 'model', r.get('m_Lmodel'))
print()
print('--- Unit 表 m_SkinId / m_HeroAllSkin ---')
ut = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
u = {ut['dict'][i]['key'][0]: r for i, r in enumerate(ut['rows'])}
for b in (2901,2902,2903,2904,2905,2906):
    r = u.get(b) or {}
    print(b, 'skin', r.get('m_SkinId'), 'allskin', r.get('m_HeroAllSkin'), 'advskin', r.get('m_HeroAdvancedSkin'))