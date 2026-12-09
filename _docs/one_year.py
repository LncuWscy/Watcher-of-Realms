import os, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
for f in ('BG_OneYearLoginLoading.unity3d','bg_assassin_loading.unity3d'):
    print('===', f)
    for tag, base in (('OURS', OURS), ('NEW', NEW)):
        p = os.path.join(base, 'UI', f)
        if not os.path.exists(p):
            print('  ', tag, 'missing'); continue
        env = UnityPy.load(p)
        for o in env.objects:
            if o.type.name != 'Texture2D':
                continue
            d = o.read()
            nm = str(getattr(d, 'm_Name', '') or '')
            print('  ', tag, nm, os.path.getsize(p), hashlib.md5(o.get_raw_data()).hexdigest()[:10])