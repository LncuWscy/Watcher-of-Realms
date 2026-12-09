import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Art'
for f in ('fx_ui_login_fire.unity3d',):
    p = os.path.join(OURS, f)
    print('===', f, os.path.getsize(p))
    env = UnityPy.load(p)
    for o in env.objects:
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
        except Exception:
            nm = ''
        print('  ', o.type.name, repr(nm)[:70])