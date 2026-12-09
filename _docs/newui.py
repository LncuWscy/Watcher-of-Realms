import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\UI'
OUT = r'D:\Yx\WOR\_docs\newui'
os.makedirs(OUT, exist_ok=True)
cands = ['Form_UnionWeekBossSaveConfirm', 'tavern_bg_02', 'activity_bg_Event_calendar_redesign_snow',
         'activity_bg_calendar_redesign', 'gvg_season_S17_bg_01', 'activity_mercenary_profile_bg5']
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