import os
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
for d in ('Art','UI','AutoGen'):
    p = os.path.join(NEW, d)
    if not os.path.isdir(p): continue
    for root, _, fs in os.walk(p):
        for f in fs:
            fl = f.lower()
            if 'ahd26' in fl or 'cd_pub' in fl or 'summon' in fl:
                fp = os.path.join(root, f)
                print(d, os.path.relpath(fp, p), os.path.getsize(fp))