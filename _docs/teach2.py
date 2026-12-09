# -*- coding: utf-8 -*-
import os, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
p = os.path.join(NEW, 'UI', 'Form_BattleLoading.unity3d')
env = UnityPy.load(p)
byid = {o.path_id: o for o in env.objects}
o = byid.get(-4677122709474543136)
print('comp', o.type.name)
tt = o.read_typetree()
print(json.dumps(tt, ensure_ascii=False)[:600])
print()
sp = tt.get('m_Sprite') or {}
print('sprite ref', sp)
if sp.get('m_PathID'):
    tgt = byid.get(sp['m_PathID'])
    if tgt:
        print('sprite obj', tgt.type.name, repr(getattr(tgt.read(), 'm_Name', None)))