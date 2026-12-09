# -*- coding: utf-8 -*-
"""验证：语言池块 = 按 Skill 表物理行序、按 schema 字段序、去重后的 m_m 文本序列。"""
import sys, struct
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
fields = [f['name'] for f in t['schema']]
print('schema head', fields[:8])

env2 = UnityPy.load(DOC + r'\AllLanguageCN.unity3d')
for o in env2.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    break
lay = E.parse_layout(b)
pool = lay['pool']

# 2369: 已知真值块 45770..45782
seq = []
seen = set()
for i, e in enumerate(t['dict']):
    sid = e['key'][0]
    if not (236900 <= sid <= 236999): continue
    r = t['rows'][i]
    for f in ('m_mSkillName', 'm_mSkillDesc', 'm_mSkillSimpleDesc', 'm_mBuffName'):
        v = r.get(f)
        if not v or v in seen: continue
        seen.add(v); seq.append((sid, f, v))
print('generated seq len', len(seq))
for sid, f, v in seq[:20]:
    print('  %d %-20s %s' % (sid, f, v[:50].replace('\n',' ')))
print('--- actual pool 45770..45790')
for i in range(45770, 45790):
    print('  %d | %s' % (i, (pool[i] or '')[:50].replace('\n',' ')))
