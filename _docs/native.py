import re
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
def dec(p):
    return open(p,'rb').read().translate(bytes(i ^ 42 for i in range(256)))
for tag, p in (('OLD', OLD), ('NEW', NEW)):
    d = dec(p)
    idx = [m.start() for m in re.finditer(rb'SetNativeSize', d)]
    print('===', tag, len(idx))
    for i in idx:
        print('  ', d[max(0,i-160):i+60])