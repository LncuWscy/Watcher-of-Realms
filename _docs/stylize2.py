import os, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Art'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Art'
f = 'fx_ui_stylize_dlc_loading_spine_pub.unity3d'
for tag, base in (('OURS', OURS), ('NEW', NEW)):
    p = os.path.join(base, f)
    print('===', tag, os.path.getsize(p))
    env = UnityPy.load(p)
    for o in env.objects:
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
        except Exception:
            nm = ''
        if o.type.name in ('Texture2D','TextAsset','MonoBehaviour'):
            print('   ', o.type.name, repr(nm)[:60], len(o.get_raw_data()))