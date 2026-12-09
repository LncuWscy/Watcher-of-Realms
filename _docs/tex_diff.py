# -*- coding: utf-8 -*-
import os, sys, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
# 找 Texture2D 名字里的差异（加载图）
def tex(base, f):
    p = os.path.join(base, 'UI', f)
    env = UnityPy.load(p)
    out = {}
    for o in env.objects:
        if o.type.name != 'Texture2D': continue
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
        except Exception: continue
        try: raw = o.get_raw_data()
        except Exception: raw = b''
        out[nm] = (len(raw), hashlib.md5(raw).hexdigest()[:12])
    return out
for f in ('BG_relese.unity3d','BG_ingame.unity3d','LoginSplash.unity3d','BG_startfight.unity3d'):
    a = tex(OURS, f); b = tex(NEW, f)
    print('===', f)
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k): print('   DIFF', k, a.get(k), '->', b.get(k))