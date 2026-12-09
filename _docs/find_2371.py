# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
for tag, base in (('OURS', SA), ('NEW', r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets')):
    hits = {}
    for d in ('UI','OfflineGoT','OfflineGlobal','OfflineShape'):
        p = os.path.join(base, d)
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
                if nm.startswith('HeroHead_') and ('2371' in nm or '2366' in nm or '2439' in nm):
                    hits.setdefault(nm, []).append(d + '/' + f)
    print('===', tag)
    for k in sorted(hits): print('  ', k, hits[k])