import re
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
def dec(p):
    return open(p,'rb').read().translate(bytes(i ^ 42 for i in range(256)))
for tag, p in (('OLD', OLD), ('NEW', NEW)):
    d = dec(p)
    i = d.find(b'fx_ui_stylize_dlc_loading_spine_pub')
    print('===', tag, 'idx', i)
    if i > 0:
        print(d[max(0,i-700):i+400])