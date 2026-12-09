# -*- coding: utf-8 -*-
import os, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
def resolve(base, f, pid):
    p = os.path.join(base, 'UI', f)
    env = UnityPy.load(p)
    byid = {o.path_id: o for o in env.objects}
    o = byid.get(pid)
    if not o:
        return None
    try:
        d = o.read()
    except Exception:
        return o.type.name
    return '%s:%s' % (o.type.name, getattr(d, 'm_Name', ''))
for f in ('Form_Login.unity3d', 'Form_BattleLoading.unity3d'):
    print('===', f)
    for tag, base in (('OURS', OURS), ('NEW', NEW)):
        p = os.path.join(base, 'UI', f)
        env = UnityPy.load(p)
        refs = set()
        for o in env.objects:
            if o.type.name not in ('MonoBehaviour', 'Sprite', 'Texture2D', 'GameObject'):
                continue
            try:
                tt = o.read_typetree()
            except Exception:
                continue
            s = json.dumps(tt)
            for kw in ('FullScreenBg', 'FullScreenSplash', 'm_LoginLoadingBG', 'm_GameSplash'):
                if kw in s:
                    refs.add(kw)
        print('  ', tag, sorted(refs))