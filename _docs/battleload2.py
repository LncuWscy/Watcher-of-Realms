# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
def dump(base, tag):
    p = os.path.join(base, 'UI', 'Form_BattleLoading.unity3d')
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'GameObject': continue
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
        except Exception: continue
        if nm not in ('m_LoginLoadingBG', 'm_LoginLoadingText'): continue
        try: tt = o.read_typetree()
        except Exception: continue
        print('===', tag, nm)
        print(json.dumps(tt, ensure_ascii=False)[:900])
dump(OURS, 'OURS')
dump(NEW, 'NEW')