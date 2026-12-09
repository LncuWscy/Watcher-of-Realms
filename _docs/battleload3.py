# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
def get_comp(base, pathid):
    p = os.path.join(base, 'UI', 'Form_BattleLoading.unity3d')
    env = UnityPy.load(p)
    for o in env.objects:
        if o.path_id == pathid:
            return o
    return None
for tag, base, pid in (('OURS', OURS, 2513073397373874811), ('NEW', NEW, 1005353539934358503)):
    o = get_comp(base, pid)
    print('===', tag, o.type.name if o else 'MISSING')
    if not o: continue
    try: tt = o.read_typetree()
    except Exception as e: print('  err', e); continue
    print(json.dumps(tt, ensure_ascii=False)[:1200])