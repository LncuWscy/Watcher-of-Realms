# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
# 每个 type1 英雄：有没有 unit_<id>_high.unity3d / unit_<id>_low_h.unity3d
art = set()
for d in ('Art','AutoGen'):
    p = os.path.join(SA, d)
    if not os.path.isdir(p): continue
    for root, _, fs in os.walk(p):
        for f in fs: art.add(f)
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
missing = []
for bid, r in sorted(u.items()):
    if r.get('m_Type') != 1: continue
    names = []
    for s in [r.get('m_SkinId')] + list(r.get('m_HeroAllSkin') or []) + [bid*1000]:
        if not s: continue
        row = skidx.get(s)
        if row and row.get('m_Lmodel'): names.append(row['m_Lmodel'])
    ok = any((n + '.unity3d') in art for n in names)
    if not ok:
        missing.append((bid, names[:2]))
print('type1 没有模型资源的:', len(missing))
for m in missing: print('  ', m)