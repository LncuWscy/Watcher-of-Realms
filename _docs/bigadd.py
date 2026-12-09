import os, json
d = json.load(open(r'D:\Yx\WOR\_docs\asset_diff.json', encoding='utf-8'))
big = []
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
for k in d['added']:
    p = os.path.join(NEW, k)
    try:
        s = os.path.getsize(p)
    except OSError:
        continue
    if s > 400000:
        big.append((s, k))
big.sort(reverse=True)
print('added big files', len(big))
for s, k in big[:40]:
    print('%8.2f MB  %s' % (s/1048576, k))