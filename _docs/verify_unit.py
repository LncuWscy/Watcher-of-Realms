# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim

B = r'D:\Yx\WOR\_docs\build154\Document.unity3d'
env = UnityPy.load(B)
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d,'m_Name',''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)

t = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
u = {r['m_ID']: r for r in t['rows']}
print('Unit rows', len(t['rows']))
print()
print('=== 权游 6 英雄是否还在 ===')
for i in (2336,2337,2338,2339,2340,2341):
    r = u.get(i)
    print('  %d %s type=%s q=%s' % (i, 'YES' if r else 'MISSING', r.get('m_Type') if r else '-', r.get('m_Quality') if r else '-'))
print()
print('=== 新英雄是否进来了 ===')
for i in (2376,2383,2390,2432,2434,2435,2437,2440,2446,2447,2449,2461):
    r = u.get(i)
    print('  %d %s type=%s q=%s prof=%s' % (i, 'YES' if r else 'MISSING',
          r.get('m_Type') if r else '-', r.get('m_Quality') if r else '-', r.get('m_Profession') if r else '-'))
print()
print('=== 转正 3 个 ===')
for i in (2346,2366,2371):
    r = u.get(i)
    print('  %d type=%s (旧端应为 2，新端为 1)' % (i, r.get('m_Type') if r else '-'))
