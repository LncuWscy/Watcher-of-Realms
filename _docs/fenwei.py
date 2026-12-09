import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Art'
OUT = r'D:\Yx\WOR\_docs\fenwei'
os.makedirs(OUT, exist_ok=True)
cands = [f for f in os.listdir(NEW) if 'fenwei' in f.lower() and 'loading' in f.lower()]
print('cands', cands)
for f in cands:
    p = os.path.join(NEW, f)
    try:
        env = UnityPy.load(p)
    except Exception:
        print(' ', f, 'err'); continue
    for o in env.objects:
        if o.type.name != 'Texture2D':
            continue
        try:
            d = o.read(); img = d.image
        except Exception:
            continue
        if img.width < 200:
            continue
        fn = f[:-8] + '__' + str(getattr(d,'m_Name','')) + '.png'
        img.save(os.path.join(OUT, fn))
        print('  saved', fn, img.size)