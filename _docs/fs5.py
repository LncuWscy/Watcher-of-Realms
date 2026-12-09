# -*- coding: utf-8 -*-
import os, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
p = os.path.join(NEW, 'UI', 'Form_Login.unity3d')
env = UnityPy.load(p)
byid = {o.path_id: o for o in env.objects}
def walk(pid, depth=0):
    o = byid.get(pid)
    if not o or depth > 4:
        return
    try:
        tt = o.read_typetree()
    except Exception:
        return
    if o.type.name == 'RectTransform':
        for c in (tt.get('m_Children') or []):
            cp = c['m_PathID']
            co = byid.get(cp)
            if not co:
                continue
            try:
                d = co.read()
                nm = str(getattr(d, 'm_Name', '') or '')
            except Exception:
                nm = ''
            print('  ' * depth, 'child', cp, nm)
            walk(cp, depth + 1)
    if o.type.name == 'GameObject':
        for c in (tt.get('m_Component') or []):
            cp = c['component']['m_PathID']
            co = byid.get(cp)
            if not co:
                continue
            try:
                ctt = co.read_typetree()
            except Exception:
                continue
            sp = ctt.get('m_Sprite')
            if sp and sp.get('m_PathID'):
                tgt = byid.get(sp['m_PathID'])
                if tgt:
                    try:
                        tn = getattr(tgt.read(), 'm_Name', None)
                    except Exception:
                        tn = None
                    print('  ' * depth, '  SPRITE ->', tn)
walk(-3699536534109561455)