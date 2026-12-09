# -*- coding: utf-8 -*-
import os, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
p = os.path.join(NEW, 'UI', 'Form_BattleLoading.unity3d')
env = UnityPy.load(p)
byid = {o.path_id: o for o in env.objects}
for o in env.objects:
    if o.type.name != 'GameObject':
        continue
    d = o.read()
    nm = str(getattr(d, 'm_Name', '') or '')
    if nm != 'TeachingSceneBackdrop':
        continue
    print('=== TeachingSceneBackdrop', o.path_id)
    tt = o.read_typetree()
    print(json.dumps(tt, ensure_ascii=False)[:500])
    for c in tt.get('m_Component') or []:
        pid = c['component']['m_PathID']
        comp = byid.get(pid)
        if not comp:
            continue
        try:
            ctt = comp.read_typetree()
        except Exception:
            continue
        print('  ', comp.type.name, json.dumps(ctt, ensure_ascii=False)[:350])