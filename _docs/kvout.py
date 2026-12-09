import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\UI'
OUT = r'D:\Yx\WOR\_docs\kvout'
os.makedirs(OUT, exist_ok=True)
cands = ['fx_ui_2026_DLC_KV_loading_bg', 'fx_ui_2026_DLC_KV_loading_01', 'fx_ui_2026_DLC_KV_loading_02']
for nm in cands:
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
        img.save(os.path.join(OUT, nm + '.png'))
        print('saved', nm, img.size)