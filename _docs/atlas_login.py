import os, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\UI'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\UI'
for f in ('Atlas_Login.unity3d',):
    print('===', f)
    data = {}
    for tag, base in (('OURS', OURS), ('NEW', NEW)):
        p = os.path.join(base, f)
        env = UnityPy.load(p)
        m = {}
        for o in env.objects:
            if o.type.name not in ('Sprite', 'Texture2D'):
                continue
            try:
                d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
            except Exception:
                continue
            m[(o.type.name, nm)] = hashlib.md5(o.get_raw_data()).hexdigest()[:8]
        data[tag] = m
        print(' ', tag, len(m))
    a, b = data['OURS'], data['NEW']
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k):
            print('   DIFF', k, a.get(k), '->', b.get(k))