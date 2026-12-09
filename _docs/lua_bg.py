# -*- coding: utf-8 -*-
import os, re
p = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
raw = open(p, 'rb').read()
dec = raw.translate(bytes(i ^ 42 for i in range(256)))
for pat in (b'BG_relesease', b'BG_ingame', b'LoginLoading', b'FullScreenBg', b'm_GameSplash', b'bg_relesease'):
    idx = [m.start() for m in re.finditer(re.escape(pat), dec)][:4]
    print(pat, len(idx))
    for i in idx[:2]:
        print('    ', dec[max(0, i-90):i+90])