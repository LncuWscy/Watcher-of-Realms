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
ut = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
u = {ut['dict'][i]['key'][0]: r for i, r in enumerate(ut['rows'])}
sk = delim.parse_table(tabs['Skill'], name='Skill', decode=True)
skidx = {}
for i, r in enumerate(sk['rows']):
    skidx.setdefault(sk['dict'][i]['key'][0], r)
for b in (2347, 2369, 2366):
    r = u.get(b) or {}
    print('===', b, 'prof', r.get('m_Profession'), 'q', r.get('m_Quality'), 'camp', r.get('m_Camp'))
    print('   talent', r.get('m_HeroTalent'))
    print('   skills', r.get('m_HeroSkillLevelupList'))
    for s in (r.get('m_HeroSkillLevelupList') or [])[:6]:
        row = skidx.get(s)
        if row: print('      ', s, 'icon', row.get('m_SkillIcon'), 'media', row.get('m_SkillMedia'))