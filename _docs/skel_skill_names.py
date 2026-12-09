# -*- coding: utf-8 -*-
import os, sys, json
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
sk = delim.parse_table(tabs['Skill'], name='Skill', decode=True)
idx = {}
for i, r in enumerate(sk['rows']):
    k = tuple(sk['dict'][i]['key'])
    idx[k] = r
for b in (2901, 2902, 2903, 2904, 2905, 2906):
    print('===', b)
    for lvl in (1,):
        for j in range(1, 8):
            k = (b*100 + j, lvl)
            r = idx.get(k)
            if not r: continue
            print('   ', k[0], 'icon', r.get('m_SkillIcon'), 'classify', r.get('m_Classify'))
print()
print('--- LittleSkeletonHeroGallery ---')
g = delim.parse_table(tabs['LittleSkeletonHeroGallery'], name='LittleSkeletonHeroGallery', decode=True)
print('rows', len(g['rows']), 'pool', g['pool'][:10])
for i, r in enumerate(g['rows'][:8]):
    print('  ', g['dict'][i]['key'], {k: v for k, v in r.items() if not isinstance(v, list)})