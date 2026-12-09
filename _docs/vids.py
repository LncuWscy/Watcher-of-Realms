import os
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Videos'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Videos'
for tag, p in (('OURS', OURS), ('NEW', NEW)):
    if not os.path.isdir(p):
        print(tag, 'no Videos'); continue
    fs = sorted(os.listdir(p))
    print('===', tag, len(fs))
    for f in fs:
        if any(k in f.lower() for k in ('login','load','enter','movie','cg')):
            print('  ', f, os.path.getsize(os.path.join(p, f)))