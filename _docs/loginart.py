import os
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Art'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Art'
for tag, base in (('OURS', OURS), ('NEW', NEW)):
    fs = [f for f in sorted(os.listdir(base)) if 'login' in f.lower()]
    print('===', tag, len(fs))
    for f in fs:
        print('  ', f, os.path.getsize(os.path.join(base, f)))