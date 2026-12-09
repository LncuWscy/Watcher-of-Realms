# -*- coding: utf-8 -*-
"""重建缺头像名单：按客户端真实 sprite 集合，逐个 type=1 英雄核头。"""
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
UI = os.path.join(SA, 'UI')

print('扫描 sprite ...')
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
print('sprites', len(sprites))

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

def head_of(bid):
    r = u.get(bid) or {}
    sid = r.get('m_SkinId') or 0
    if sid: 
        s = skidx.get(sid)
        if s and s.get('m_HeroHead'): return s['m_HeroHead'], 'm_SkinId'
    for s2 in (r.get('m_HeroAllSkin') or []):
        s = skidx.get(s2)
        if s and s.get('m_HeroHead'): return s['m_HeroHead'], 'm_HeroAllSkin'
    s = skidx.get(bid * 1000)
    if s and s.get('m_HeroHead'): return s['m_HeroHead'], 'skin*1000'
    return None, 'none'

nohead = []
detail = {}
for bid, r in sorted(u.items()):
    if r.get('m_Type') != 1: continue
    name, how = head_of(bid)
    ok = bool(name) and name in sprites
    if not ok:
        nohead.append(bid)
        detail[bid] = {'sprite': name, 'how': how, 'in_atlas': bool(name) and name in sprites}
print('type1 heroes', sum(1 for r in u.values() if r.get('m_Type')==1))
print('no head', len(nohead))
print(nohead)
for b in nohead: print('  ', b, detail[b])
json.dump({'no_head': nohead, 'detail': detail}, open(r'D:\Yx\WOR\_docs\nohead154.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)