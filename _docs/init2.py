# -*- coding: utf-8 -*-
import os, sys, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
def objs(base):
    p = os.path.join(base, 'init.unity3d')
    env = UnityPy.load(p)
    out = {}
    for o in env.objects:
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
        except Exception: nm = ''
        try: raw = o.get_raw_data()
        except Exception: raw = b''
        out[(o.type.name, nm)] = (len(raw), hashlib.md5(raw).hexdigest()[:10])
    return out
a = objs(OURS); b = objs(NEW)
print('objs', len(a), len(b))
ch = [(k, a.get(k), b.get(k)) for k in sorted(set(a)|set(b), key=str) if a.get(k) != b.get(k)]
print('changed', len(ch))
for c in ch[:40]: print('  ', c)