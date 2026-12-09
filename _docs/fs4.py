# -*- coding: utf-8 -*-
import os, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
p = os.path.join(NEW, 'UI', 'Form_Login.unity3d')
env = UnityPy.load(p)
byid = {o.path_id: o for o in env.objects}
for o in env.objects:
    if o.type.name != 'GameObject':
        continue
    d = o.read()
    nm = str(getattr(d, 'm_Name', '') or '')
    if nm not in ('FullScreenBg', 'FullScreenSplash'):
        continue
    tt = o.read_typetree()
    print('===', nm, 'pathid', o.path_id)
    rt = byid.get(tt['m_Component'][0]['component']['m_PathID'])
    rtt = rt.read_typetree()
    print('   parent', rtt.get('m_Father'))
    print('   children', rtt.get('m_Children'))
    print('   size', rtt.get('m_SizeDelta'))