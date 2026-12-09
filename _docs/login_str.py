# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
def strings(base, f):
    p = os.path.join(base, 'UI', f)
    env = UnityPy.load(p)
    out = set()
    for o in env.objects:
        if o.type.name not in ('GameObject','MonoBehaviour','RectTransform','Transform'): continue
        try: d = o.read_typetree()
        except Exception: continue
        def walk(x):
            if isinstance(x, dict):
                for v in x.values(): walk(v)
            elif isinstance(x, list):
                for v in x: walk(v)
            elif isinstance(x, str):
                if 2 <= len(x) <= 60: out.add(x)
        walk(d)
    return out
a = strings(OURS, 'Form_Login.unity3d')
b = strings(NEW, 'Form_Login.unity3d')
print('only in NEW:', sorted(b - a)[:40])
print()
print('only in OURS:', sorted(a - b)[:20])