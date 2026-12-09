# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
want = set()
for b in (2336,2337,2338,2339,2340,2341,2366,2371,2439,2240,2243,2296,2297):
    want.add('HeroHead_%d' % b)
    want.add('HeroHead_%d11' % b)
    want.add('HeroBust_%d' % b)
    want.add('HeroBust_%d11' % b)
found = {}
for d in ('UI','OfflineGoT','OfflineGlobal','OfflineShape','OfflineLogin','OfflineMallArt','OfflineActivityArt','OfflineSkinSaleArt'):
    p = os.path.join(SA, d)
    if not os.path.isdir(p): continue
    for f in sorted(os.listdir(p)):
        if not f.endswith('.unity3d'): continue
        try: env = UnityPy.load(os.path.join(p, f))
        except Exception: continue
        for o in env.objects:
            if o.type.name != 'Sprite': continue
            try:
                dd = o.read(); nm = str(getattr(dd,'m_Name','') or '')
            except Exception: continue
            if nm in want: found.setdefault(nm, []).append(d + '/' + f)
print('found', len(found))
for w in sorted(want):
    print(' ', w, found.get(w, 'MISSING'))