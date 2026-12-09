# -*- coding: utf-8 -*-
import os, sys, json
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
ut = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
u = {ut['dict'][i]['key'][0]: r for i, r in enumerate(ut['rows'])}
print('=== 1.6.54 新上线的三个（2346/2366/2371）数据完整度 ===')
for b in (2346, 2366, 2371):
    r = u.get(b) or {}
    print(b, 'name', repr(r.get('m_mName')), 'talent', r.get('m_HeroTalent'), 'allskin', r.get('m_HeroAllSkin'))
print()
print('=== 2366 vs 2369 资源对比 ===')
for tag in ('2366','2369'):
    arts = []
    for d in ('Art',):
        p = os.path.join(SA, d)
        for f in os.listdir(p):
            if tag in f: arts.append(f)
    print(tag, 'art files', arts)