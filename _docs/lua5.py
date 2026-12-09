import re
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
def dec(p):
    return open(p,'rb').read().translate(bytes(i ^ 42 for i in range(256)))
for tag, p in (('OLD', OLD), ('NEW', NEW)):
    d = dec(p)
    print('===', tag)
    for kw in (b'Splash', b'LoginLoading', b'LoginBg', b'LoginBG'):
        idx = [m.start() for m in re.finditer(re.escape(kw), d)]
        print('  ', kw, len(idx))
        for i in idx[:2]:
            print('      ', d[max(0,i-100):i+100])