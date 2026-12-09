# -*- coding: utf-8 -*-
"""检验假设：语言池里某英雄的文本块 = 按 Skill 表物理行序、每行 4 个 m_m 字段（全局去重、跳过空）。
   用块长度对账。"""
import sys, struct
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
rows = []
for i, e in enumerate(t['dict']):
    rows.append((e['key'][0], e['key'][1]))
for hid, blk in ((2439,53),(2380,None),(2377,18),(2422,None),(2369,None)):
    cnt = sum(1 for sid, lv in rows if hid*1000 <= sid < hid*1000+1000)
    print('hero %d rows=%d -> x4 = %d' % (hid, cnt, cnt*4))
