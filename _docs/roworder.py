# -*- coding: utf-8 -*-
"""验证：语言池里某英雄的技能块顺序 == Skill 表物理行序。"""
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
order = []
for i, e in enumerate(t['dict']):
    sid = e['key'][0]
    if 236900 <= sid <= 236999:
        order.append((i, sid))
print('2369 skills in physical row order:')
for i, sid in order[:30]:
    print('  row %-6d id %d' % (i, sid))
