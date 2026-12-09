# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
p = os.path.join(OURS, 'UI', 'Form_BattleLoading.unity3d')
env = UnityPy.load(p)
for o in env.objects:
    if o.type.name != 'AssetBundle': continue
    d = o.read()
    print('name', getattr(d, 'm_Name', None))
    cont = getattr(d, 'm_Container', None) or []
    for c in cont:
        print('   ', c)
    deps = getattr(d, 'm_Dependencies', None) or []
    print('deps', deps)