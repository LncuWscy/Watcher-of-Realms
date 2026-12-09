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

# 1) Skill 236601 / 236605 的 icon -> 找对应 UI 资源名
sk = delim.parse_table(tabs['Skill'], name='Skill', decode=True)
idx = {}
for i, r in enumerate(sk['rows']):
    idx[tuple(sk['dict'][i]['key'])] = r
for k in ((236601,1),(236605,1),(236611,1),(236613,1)):
    r = idx.get(k)
    if r: print(k, 'icon', r.get('m_SkillIcon'), 'script', r.get('m_script'), 'media', r.get('m_SkillMedia'))
print()
# 2) 2366 的皮肤行
skn = delim.parse_table(tabs['Skin'], name='Skin', decode=True)
sidx = {skn['dict'][i]['key'][0]: r for i, r in enumerate(skn['rows'])}
for s in (2366000, 2366100):
    r = sidx.get(s)
    if r: print('skin', s, 'model', r.get('m_Lmodel'), 'head', r.get('m_HeroHead'), 'bust', r.get('m_HeroBust'))