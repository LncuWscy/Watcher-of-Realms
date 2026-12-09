import re
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
d = open(NEW,'rb').read().translate(bytes(i ^ 42 for i in range(256)))
for kw in (b'2026_DLC_KV', b'stylize', b'Stylize', b'Loading_bg', b'm_Bg_Image'):
    idx = [m.start() for m in re.finditer(re.escape(kw), d)]
    print('===', kw, len(idx))
    for i in idx[:4]:
        print('   ', d[max(0,i-90):i+90])