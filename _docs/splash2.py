# -*- coding: utf-8 -*-
import os, sys, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
def sig(base, f):
    p = os.path.join(base, 'UI', f)
    if not os.path.exists(p): return None
    env = UnityPy.load(p)
    out = []
    for o in env.objects:
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
        except Exception: nm = ''
        try: raw = o.get_raw_data()
        except Exception: raw = b''
        out.append((o.type.name, nm, hashlib.md5(raw).hexdigest()[:10]))
    return sorted(out)
diff = []; same = 0
for f in sorted(os.listdir(os.path.join(OURS,'UI'))):
    if not f.endswith('.unity3d'): continue
    if not any(k in f for k in ('BG_','Loading','loading','Login','login')): continue
    a = sig(OURS, f); b = sig(NEW, f)
    if a is None or b is None: continue
    if a == b: same += 1
    else: diff.append(f)
print('same', same, 'diff', len(diff))
for f in diff[:40]: print('  ', f)