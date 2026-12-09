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
r = u.get(2366) or {}
print('2366 type', r.get('m_Type'), 'q', r.get('m_Quality'), 'prof', r.get('m_Profession'), 'camp', r.get('m_Camp'))
print('  skills', r.get('m_HeroSkillLevelupList'))
print('  talent', r.get('m_HeroTalent'))
print('  allskin', r.get('m_HeroAllSkin'))
sk = delim.parse_table(tabs['Skill'], name='Skill', decode=True)
seen = set()
for i, row in enumerate(sk['rows']):
    k = sk['dict'][i]['key'][0]
    if not str(k).startswith('2366') or k in seen: continue
    seen.add(k)
    print('  skill', k, 'icon', row.get('m_SkillIcon'), 'script', row.get('m_script'))
    if len(seen) >= 12: break