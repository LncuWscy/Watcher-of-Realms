# -*- coding: utf-8 -*-
import os, sys, hashlib, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
# Form_BattleLoading 里的 m_LoginLoadingBG 变了 —— 这就是登录过场背景
for tag, base in (('OURS', OURS), ('NEW', NEW)):
    p = os.path.join(base, 'UI', 'Form_BattleLoading.unity3d')
    env = UnityPy.load(p)
    print('===', tag)
    for o in env.objects:
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
        except Exception: continue
        if o.type.name in ('Texture2D','Sprite'):
            print('   ', o.type.name, repr(nm), len(o.get_raw_data()))
        elif o.type.name == 'GameObject' and 'Login' in nm:
            print('   GO', repr(nm))