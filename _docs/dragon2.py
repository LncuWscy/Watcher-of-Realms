import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\UI'
OUT = r'D:\Yx\WOR\_docs\dragon2'
os.makedirs(OUT, exist_ok=True)
cands = ['gamepass_golden_dragon_pic_bg', 'guild_twoheads_boss_main_bg', 'guild_twoheads_boss_bg',
         'activity_sm_kv_bg_loading', 'activity_sm_kv_bg_1', 'gvg_peak_bg', 'guide_bg']
for nm in cands:
    p = os.path.join(NEW, nm + '.unity3d')
    if not os.path.exists(p):
        print(nm, 'missing'); continue
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'Texture2D':
            continue
        try:
            d = o.read()
            img = d.image
        except Exception:
            continue
        if img.width < 800:
            continue
        img.save(os.path.join(OUT, nm + '.png'))
        print('saved', nm, img.size)