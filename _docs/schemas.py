# -*- coding: utf-8 -*-
import sys, os
sys.path.insert(0, r'D:\\Yx\\WOR\\WOR_Offline\\server')
import delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document'
env = UnityPy.load(os.path.join(DOC,'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d,'m_Name',''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
for nm in ('Unit','Skill','Awakening','HeroInfo','HeroStory','Item','Skin','HeroAdvanced'):
    if nm not in tabs:
        print(nm, 'MISSING'); continue
    t = delim.parse_table(tabs[nm], name=nm)
    fields = [f['name'] for f in t['schema']]
    mm = [f for f in fields if f.startswith('m_m')]
    print('%-14s rows=%-6d keys=%s' % (nm, len(t['rows']), t['dict_key_types']))
    print('    m_m fields:', mm)