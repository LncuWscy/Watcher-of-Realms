import re
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
d = open(NEW,'rb').read().translate(bytes(i ^ 42 for i in range(256)))
for kw in (b'm_Bg_Image', b'SetImageFormLocal', b'fx_ui_login_fire', b'_DoSplash', b'FullScreenBg', b'TeachingScene'):
    idx = [m.start() for m in re.finditer(re.escape(kw), d)]
    print('===', kw, len(idx))
    for i in idx[:2]:
        print('   ', d[max(0,i-160):i+160])