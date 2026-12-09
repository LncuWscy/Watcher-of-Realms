import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Art'
OUT = r'D:\Yx\WOR\_docs\spine'
os.makedirs(OUT, exist_ok=True)
cands = [f for f in os.listdir(NEW) if 'load_spine' in f or 'loading_spine' in f or 'ActALinkage' in f]
print('cands', cands)
for f in cands:
    p = os.path.join(NEW, f)
    try:
        env = UnityPy.load(p)
    except Exception as e:
        print(' ', f, 'err', e); continue
    for o in env.objects:
        if o.type.name != 'Texture2D':
            continue
        try:
            d = o.read()
            img = d.image
        except Exception:
            continue
        if img.width < 300:
            continue
        img.save(os.path.join(OUT, f[:-8] + '_' + str(getattr(d,'m_Name','')) + '.png'))
        print('  saved', f, img.size)