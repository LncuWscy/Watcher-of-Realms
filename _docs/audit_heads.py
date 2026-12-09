# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, hero_roster as R
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
# 1) 真实 sprite 集合（只扫 UI 目录，快）
sprites = set()
for f in sorted(os.listdir(os.path.join(SA, 'UI'))):
    if not f.endswith('.unity3d'): continue
    try: env = UnityPy.load(os.path.join(SA, 'UI', f))
    except Exception: continue
    for o in env.objects:
        if o.type.name != 'Sprite': continue
        try:
            d = o.read(); nm = str(getattr(d,'m_Name','') or '')
        except Exception: continue
        if nm: sprites.add(nm)
print('sprites', len(sprites))
# 2) 每个 type=1 英雄按客户端三步取头像，看有没有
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
def head(bid):
    r = u.get(bid) or {}
    sid = r.get('m_SkinId') or 0
    if sid and (skidx.get(sid) or {}).get('m_HeroHead'):
        return skidx[sid]['m_HeroHead']
    for s2 in (r.get('m_HeroAllSkin') or []):
        if (skidx.get(s2) or {}).get('m_HeroHead'): return skidx[s2]['m_HeroHead']
    s = skidx.get(bid*1000)
    if s and s.get('m_HeroHead'): return s['m_HeroHead']
    return None
bad = []
for bid, r in sorted(u.items()):
    if r.get('m_Type') != 1: continue
    h = head(bid)
    if not h or h not in sprites:
        bad.append((bid, h, R.override_name(bid) or r.get('m_mName')))
print('type1 without usable head:', len(bad))
for b in bad: print('  ', b)