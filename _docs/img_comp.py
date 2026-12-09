# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
PID_IMG = -1165572757592648981
for tag, base in (('OURS', OURS), ('NEW', NEW)):
    p = os.path.join(base, 'UI', 'Form_BattleLoading.unity3d')
    env = UnityPy.load(p)
    byid = {o.path_id: o for o in env.objects}
    o = byid.get(PID_IMG)
    print('===', tag, o.type.name if o else 'MISSING')
    tt = o.read_typetree()
    print('  sprite ref', tt.get('m_Sprite'))
    sp = tt.get('m_Sprite') or {}
    if sp.get('m_PathID'):
        tgt = byid.get(sp['m_PathID'])
        if tgt:
            print('  sprite obj:', tgt.type.name, repr(getattr(tgt.read(), 'm_Name', None)))
    print('  enabled', tt.get('m_Enabled'), 'color', tt.get('m_Color'))