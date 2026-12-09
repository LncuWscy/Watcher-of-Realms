# -*- coding: utf-8 -*-
"""验证池块生成规则：技能 id 升序 × 字段序，池内去重。
   用 2369（已知真值）反推，再套到 4 个打码英雄。"""
import sys, struct, json, io
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'

env = UnityPy.load(DOC + r'\Document.unity3d')
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc, str) else bytes(sc)
t = delim.parse_table(tabs['Skill'], name='Skill')
rows = {}
for i, e in enumerate(t['dict']):
    sid = e['key'][0]; lv = e['key'][1]
    rows.setdefault(sid, {})[lv] = t['rows'][i]

def skill_ids(prefix):
    return sorted(k for k in rows if prefix * 1000 <= k < prefix * 1000 + 1000)

for pfx in (2369, 2439, 2377, 2380, 2422):
    ids = skill_ids(pfx)
    print('===', pfx, 'ids', ids)
    for sid in ids:
        lv = rows[sid]
        n = set(); d = set(); s = set()
        for k, r in lv.items():
            if r.get('m_mSkillName'): n.add(r['m_mSkillName'])
            if r.get('m_mSkillDesc'): d.add(r['m_mSkillDesc'])
            if r.get('m_mSkillSimpleDesc'): s.add(r['m_mSkillSimpleDesc'])
        print('   %d levels=%s name=%s descs=%d simples=%d' % (sid, sorted(lv), sorted(n)[:2], len(d), len(s)))
