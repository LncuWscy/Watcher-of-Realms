# -*- coding: utf-8 -*-
import os
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
OUT = r'D:\Yx\WOR\_docs\texout5'
os.makedirs(OUT, exist_ok=True)
cands = ['Loading_Bg_Main_1011', 'Loading_anniversary3rd_PicStory_1', 'Loading_anniversary_01',
         'Loading3rd_game_01', 'Loading_MultiPlayerBoss_01', 'BG_DesertMap_Loading',
         'Loading_ActivityWarrior_01', 'Loading_Qinming_01']
for nm in cands:
    p = os.path.join(NEW, 'UI', nm + '.unity3d')
    if not os.path.exists(p):
        print(nm, 'missing')
        continue
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'Texture2D':
            continue
        d = o.read()
        try:
            img = d.image
        except Exception:
            continue
        if img.width < 1000:
            continue
        fn = nm + '.png'
        img.save(os.path.join(OUT, fn))
        print('saved', fn, img.size)