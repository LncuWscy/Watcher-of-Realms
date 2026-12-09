# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
UI = os.path.join(SA, 'UI')
sprites = set()
for f in sorted(os.listdir(UI)):
    if not f.endswith('.unity3d'): continue
    try: env = UnityPy.load(os.path.join(UI, f))
    except Exception: continue
    for o in env.objects:
        if o.type.name != 'Sprite': continue
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
        except Exception: continue
        if nm: sprites.add(nm)
env = UnityPy.load(os.path.join(SA, 'Document', 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
sk = delim.parse_table(tabs['Skin'], name='Skin', decode=True)
skidx = {sk['dict'][i]['key'][0]: r for i, r in enumerate(sk['rows'])}
ut = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
u = {ut['dict'][i]['key'][0]: r for i, r in enumerate(ut['rows'])}
BAD = [2240,2243,2296,2297,2336,2337,2338,2339,2340,2341,2366,2371,2439]
for b in BAD:
    r = u.get(b) or {}
    cands = []
    sid = r.get('m_SkinId') or 0
    for s in ([sid] if sid else []) + list(r.get('m_HeroAllSkin') or []) + [b*1000]:
        row = skidx.get(s)
        if not row: continue
        h = row.get('m_HeroHead'); bs = row.get('m_HeroBust')
        cands.append((s, h, h in sprites if h else False, bs, bs in sprites if bs else False))
    print('===', b, 'skinId', sid, 'allskin', r.get('m_HeroAllSkin'))
    for c in cands:
        print('    skin %-9d head %-22s %-8s bust %-22s %s' % (c[0], c[1], 'OK' if c[2] else 'MISS', c[3], 'OK' if c[4] else 'MISS'))