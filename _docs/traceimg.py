# -*- coding: utf-8 -*-
import os, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
def trace(base, tag):
    p = os.path.join(base, 'UI', 'Form_Login.unity3d')
    env = UnityPy.load(p)
    byid = {o.path_id: o for o in env.objects}
    print('===', tag)
    # 找所有 GameObject 里带 Image（MonoBehaviour m_Sprite）的，打印 sprite 名
    for o in env.objects:
        if o.type.name != 'GameObject':
            continue
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
            tt = o.read_typetree()
        except Exception:
            continue
        for c in (tt.get('m_Component') or []):
            comp = byid.get(c['component']['m_PathID'])
            if not comp or comp.type.name != 'MonoBehaviour':
                continue
            try:
                ctt = comp.read_typetree()
            except Exception:
                continue
            sp = ctt.get('m_Sprite')
            if not sp or not sp.get('m_PathID'):
                continue
            tgt = byid.get(sp['m_PathID'])
            sn = None
            if tgt:
                try:
                    sn = getattr(tgt.read(), 'm_Name', None)
                except Exception:
                    pass
            print('   %-28s file=%s pid=%s -> sprite=%r' % (nm, sp.get('m_FileID'), sp.get('m_PathID'), sn))
trace(OURS, 'OURS')
trace(NEW, 'NEW')