# -*- coding: utf-8 -*-
import os, sys, hashlib, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
# 逐个 UI 包比对 Texture2D 内容（只挑 >500KB 的，加载图都在这档）
diff = []
same = 0
for f in sorted(os.listdir(os.path.join(OURS, 'UI'))):
    if not f.endswith('.unity3d'): continue
    a = os.path.join(OURS, 'UI', f); b = os.path.join(NEW, 'UI', f)
    if os.path.getsize(a) < 400000: continue
    if not os.path.exists(b): continue
    try:
        ea = UnityPy.load(a); eb = UnityPy.load(b)
    except Exception: continue
    ta = {}
    for o in ea.objects:
        if o.type.name != 'Texture2D': continue
        try:
            d = o.read(); nm = str(getattr(d,'m_Name','') or '')
            ta[nm] = hashlib.md5(o.get_raw_data()).hexdigest()
        except Exception: pass
    tb = {}
    for o in eb.objects:
        if o.type.name != 'Texture2D': continue
        try:
            d = o.read(); nm = str(getattr(d,'m_Name','') or '')
            tb[nm] = hashlib.md5(o.get_raw_data()).hexdigest()
        except Exception: pass
    if ta == tb: same += 1
    else:
        ch = [k for k in set(ta)|set(tb) if ta.get(k) != tb.get(k)]
        diff.append((f, ch[:4]))
print('same', same, 'diff', len(diff))
for d in diff: print('  ', d)