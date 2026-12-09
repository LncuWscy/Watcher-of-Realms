# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
PID = 319254314585097532
for tag, base in (('OURS', OURS), ('NEW', NEW)):
    p = os.path.join(base, 'UI', 'Form_BattleLoading.unity3d')
    env = UnityPy.load(p)
    byid = {o.path_id: o for o in env.objects}
    o = byid.get(PID)
    print('===', tag, o.type.name if o else 'MISSING')
    if o:
        tt = o.read_typetree()
        print(json.dumps(tt, ensure_ascii=False)[:600])
        sp = tt.get('m_Sprite')
        if sp:
            tgt = byid.get(sp.get('m_PathID'))
            if tgt:
                d = tgt.read()
                print('   sprite name:', getattr(d, 'm_Name', None))