# -*- coding: utf-8 -*-
import os, shutil
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
pairs = [
    (os.path.join(SA, 'UI', 'BG_OneYearLoginLoading.unity3d'), 'BG_OneYearLoginLoading.unity3d.bak-splash'),
    (os.path.join(SA, 'Art', 'fx_ui_login_fire.unity3d'), 'fx_ui_login_fire.unity3d.bak-splash'),
]
for src, bak in pairs:
    bakp = src + '.bak-splash'
    if not os.path.exists(bakp):
        shutil.copy2(src, bakp)
        print('backup', bakp, os.path.getsize(bakp))
    else:
        print('exists', bakp)
# spine prefab 源
sp = os.path.join(NEW, 'Art', 'fx_ui_stylize_dlc_loading_spine_pub.unity3d')
print('spine src', os.path.getsize(sp))
# 森林底图
bg = os.path.join(NEW, 'UI', 'fx_ui_2026_DLC_KV_loading_bg.unity3d')
print('forest bg', os.path.getsize(bg))