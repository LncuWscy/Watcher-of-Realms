import os, json
d = json.load(open(r'D:\Yx\WOR\_docs\asset_diff.json', encoding='utf-8'))
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
rows = []
for k in d['added']:
    if not k.startswith('UI'):
        continue
    p = os.path.join(NEW, k)
    try:
        s = os.path.getsize(p)
    except OSError:
        continue
    if s > 300000:
        rows.append((s, k))
rows.sort(reverse=True)
print('added UI >300KB:', len(rows))
for s, k in rows[:40]:
    print('%8.2f MB  %s' % (s/1048576, k))