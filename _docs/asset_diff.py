# -*- coding: utf-8 -*-
import os, sys, json, hashlib

OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'

def inventory(root):
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root)
            try:
                out[rel] = os.path.getsize(p)
            except OSError:
                pass
    return out

o = inventory(OLD); n = inventory(NEW)
print('old files', len(o), 'new files', len(n))

added = sorted(set(n) - set(o))
changed = sorted(k for k in set(n) & set(o) if n[k] != o[k])
removed = sorted(set(o) - set(n))
print('added', len(added), 'size-changed', len(changed), 'removed', len(removed))

# 只看真正的官方新增（排除 Offline* 注入）
real_added = [k for k in added if not k.startswith('Offline')]
print('real added', len(real_added))
import collections
print('by top dir:', dict(sorted(collections.Counter(k.split(os.sep)[0] for k in real_added).items())))

json.dump({'added': real_added, 'changed': changed, 'removed': removed},
          open(r'D:\Yx\WOR\_docs\asset_diff.json','w',encoding='utf-8'),
          ensure_ascii=False, indent=1)

print()
print('--- 新英雄/新形态相关资源（抽样）---')
for k in real_added:
    if any(x in k for x in ('2346','2366','2371','2376','2383','2390','2432','2434','2435','2437',
                            '2440','2446','2447','2449','2461','2650','2119','2132','2174','2250')):
        print('  ', k, n[k])
