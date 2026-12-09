import re
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
def dec(p):
    return open(p,'rb').read().translate(bytes(i ^ 42 for i in range(256)))
for tag, p in (('NEW', NEW), ('OLD', OLD)):
    d = dec(p)
    i = d.find(b'm_Bg_Image')
    print('===', tag, 'at', i)
    print(d[max(0,i-200):i+300])