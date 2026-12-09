# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
hits = {}
for d in sorted(os.listdir(SA)):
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
            if nm.startswith('HeroHead_') and nm[9:13] in ('2336','2337','2338','2339','2340','2341'):
                hits.setdefault(nm, []).append(d + '/' + f)
print('GoT heads found:', len(hits))
for k in sorted(hits): print('  ', k, hits[k])