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
print('=== 2366 的全部关键字段 ===')
r = u.get(2366) or {}
for k in ('m_Type','m_Quality','m_Profession','m_Camp','m_MinLevel','m_SellPrice','m_HeroTalent',
          'm_HeroSkillLevelupList','m_HeroAllSkin','m_HeroAdvancedSkin','m_Grow','m_HeroTagShow'):
    print('  %-24s %r' % (k, r.get(k)))
print()
print('=== 与 2369（真英雄）对比 ===')
r2 = u.get(2369) or {}
for k in ('m_Type','m_Quality','m_Profession','m_SellPrice','m_HeroAllSkin'):
    print('  %-24s %r' % (k, r2.get(k)))