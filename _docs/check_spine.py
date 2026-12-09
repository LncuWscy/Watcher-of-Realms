# -*- coding: utf-8 -*-
import os, re, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW  = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
# 1) 依赖是否齐全
deps = [r'Art\shadervariants.unity3d', r'AutoGen\Art\spine\mats.unity3d', r'UI\fx_ui_2026_DLC_KV_loading_bg.unity3d']
for d in deps:
    print('DEP', d, 'OURS', os.path.exists(os.path.join(OURS, d)), 'NEW', os.path.exists(os.path.join(NEW, d)))
# 2) spine 组件在旧 dll 是否存在
old = r'D:\Yx\WOR\WOR_Offline\il2cpp\out\dump.cs'
s = open(old, encoding='utf-8', errors='replace').read()
for cls in ('SkeletonAnimation','SkeletonGraphic','SkeletonRenderer','SkeletonDataAsset'):
    print('SPINE-CLASS', cls, len(re.findall(r'class ' + cls + r'\b', s)))
# 3) spine prefab 层级
p = os.path.join(NEW, 'Art', 'fx_ui_stylize_dlc_loading_spine_pub.unity3d')
env = UnityPy.load(p)
byid = {o.path_id: o for o in env.objects}
for o in env.objects:
    if o.type.name != 'GameObject':
        continue
    d = o.read()
    nm = str(getattr(d, 'm_Name', '') or '')
    tt = o.read_typetree()
    comps = []
    for c in (tt.get('m_Component') or []):
        co = byid.get(c['component']['m_PathID'])
        if co: comps.append(co.type.name)
    print('GO', o.path_id, repr(nm), comps)