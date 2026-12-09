import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Art'
OUT = r'D:\Yx\WOR\_docs\spine2'
os.makedirs(OUT, exist_ok=True)
for nm in ('fx_ui_new_Faction_loading_spine_pub', 'fx_ui_qrj_2026_loading_spine_pub'):
    p = os.path.join(NEW, nm + '.unity3d')
    if not os.path.exists(p):
        print(nm, 'MISSING'); continue
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'Texture2D':
            continue
        try:
            d = o.read(); img = d.image
        except Exception:
            continue
        texn = str(getattr(d, 'm_Name', '') or '')
        img.save(os.path.join(OUT, nm + '__' + texn + '.png'))
        print('saved', nm, texn, img.size)