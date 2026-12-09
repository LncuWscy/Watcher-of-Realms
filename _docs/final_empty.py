# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
art = set()
for d in ('Art',):
    p = os.path.join(SA, d)
    for f in os.listdir(p): art.add(f)
env = UnityPy.load(os.path.join(SA, 'Document', 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
ut = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
u = {ut['dict'][i]['key'][0]: r for i, r in enumerate(ut['rows'])}
sk = delim.parse_table(tabs['Skin'], name='Skin', decode=True)
skidx = {sk['dict'][i]['key'][0]: r for i, r in enumerate(sk['rows'])}
print('=== 缺模型资源（卡片必空）的 type=1 英雄 ===')
bad = []
for bid, r in sorted(u.items()):
    if r.get('m_Type') != 1: continue
    names = []
    for s in [r.get('m_SkinId')] + list(r.get('m_HeroAllSkin') or []) + [bid*1000]:
        if not s: continue
        row = skidx.get(s)
        if row and row.get('m_Lmodel'): names.append(row['m_Lmodel'])
    ok = any((n + '.unity3d') in art for n in names)
    if not ok: bad.append((bid, names))
for b in bad: print('  ', b)