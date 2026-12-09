import os
for base, tag in ((r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets','OURS'),
                  (r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets','NEW')):
    print('===', tag)
    for d in ('UI','Art'):
        p = os.path.join(base, d)
        for f in sorted(os.listdir(p)):
            fl = f.lower()
            if '2026_dlc' in fl or 'dlc_kv' in fl:
                print('  ', d, f, os.path.getsize(os.path.join(p, f)))