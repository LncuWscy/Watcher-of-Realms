# -*- coding: utf-8 -*-
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
def dump(base, tag, want):
    p = os.path.join(base, 'UI', 'Form_Login.unity3d')
    env = UnityPy.load(p)
    byid = {o.path_id: o for o in env.objects}
    for o in env.objects:
        if o.type.name != 'GameObject':
            continue
        d = o.read()
        nm = str(getattr(d, 'm_Name', '') or '')
        if nm not in want:
            continue
        tt = o.read_typetree()
        print('===', tag, nm)
        for c in tt.get('m_Component') or []:
            pid = c['component']['m_PathID']
            comp = byid.get(pid)
            if not comp:
                continue
            try:
                ctt = comp.read_typetree()
            except Exception:
                continue
            sp = ctt.get('m_Sprite')
            if sp and sp.get('m_PathID'):
                tgt = byid.get(sp['m_PathID'])
                if tgt:
                    try:
                        sn = getattr(tgt.read(), 'm_Name', None)
                    except Exception:
                        sn = None
                    print('    sprite ->', sn)
dump(NEW, 'NEW', ('FullScreenBg', 'm_GameSplash', 'FullScreenSplash'))
dump(OURS, 'OURS', ('m_GameSplash', 'm_Bg'))