# -*- coding: utf-8 -*-
import sys, struct, re
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import delim, UnityPy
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
    rows[(e['key'][0], e['key'][1])] = t['rows'][i]
for hid in (2439, 2377, 2380, 2422, 2369):
    ids = sorted({sid for sid, lv in rows if hid*100 <= sid < hid*100+100})
    print('=== hero', hid, 'ids', ids)
    for sid in ids:
        r = rows.get((sid, 1)) or {}
        ct = r.get('m_CompareType') or []
        sf = r.get('m_SkillSimpleFormula') or []
        print('   %-8d type=%-2s icon=%-14s compareType=%s formula=%d' % (sid, r.get('m_Type'), r.get('m_SkillIcon'), ct, len(sf)))
