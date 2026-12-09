# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
OUT = r'D:\Yx\WOR\_docs\texout'
os.makedirs(OUT, exist_ok=True)
targets = ['BG_DesertMap_Loading_01', 'BG_DesertMap_Loading', 'BG_DragonBoss', 'BG_startfight', 'BG_ingame', 'BG_relesase']
for name in targets:
    p = os.path.join(OURS, 'UI', name + '.unity3d')
    if not os.path.exists(p):
        print(name, 'missing bundle')
        continue
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'Texture2D':
            continue
        d = o.read()
        nm = str(getattr(d, 'm_Name', '') or '')
        try:
            img = d.image
            img.save(os.path.join(OUT, name + '.png'))
            print('saved', name, img.size)
        except Exception as e:
            print('fail', name, e)