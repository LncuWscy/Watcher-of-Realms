# -*- coding: utf-8 -*-
import sys, struct, os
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
t = delim.parse_table(tabs['Skill'], name='Skill')
print('schema', [f['name'] for f in t['schema']][:14])
by = {}
for i,e in enumerate(t['dict']): by.setdefault(e['key'][0], []).append(i)
for sid in (243901, 243930, 243960, 236901, 236960, 237701, 238001, 242201, 226401):
    idxs = by.get(sid, [])
    print('=== skill', sid, 'rows', len(idxs))
    for i in idxs[:2]:
        r = t['rows'][i]
        print('    name=%r desc=%r simple=%r' % (r.get('m_mSkillName'), (r.get('m_mSkillDesc') or '')[:40], (r.get('m_mSkillSimpleDesc') or '')[:30]))