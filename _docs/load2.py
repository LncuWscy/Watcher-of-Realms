import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Art'
OUT = r'D:\Yx\WOR\_docs\load2'
os.makedirs(OUT, exist_ok=True)
cands = ['fx_ui_qrj_2026_loading_spine_pub','fx_ui_fuhuojie2026_load_01','fx_ui_guardingtaya_load',
         'fx_ui_ActImmortal_2026_load_spine_pub','fx_ui_Form_ActALinkageChallenge_B_spine_pub']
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
        if img.width < 800:
            continue
        img.save(os.path.join(OUT, nm + '.png'))
        print('saved', nm, img.size)