# -*- coding: utf-8 -*-
"""重新盖章：把改了哈希的 StreamingAssets 文件同步进 dlc-delivery.json。"""
import os, sys, json, hashlib, shutil, time

ROOT = r'D:\Yx\WOR'
P = os.path.join(ROOT, 'dlc-delivery.json')
doc = json.load(open(P, encoding='utf-8'))
files = doc['files']
print('stamped files', len(files))

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

# 1) 找出已登记但哈希变了的
changed, missing = [], []
for rel, digest in list(files.items()):
    p = os.path.join(ROOT, rel.replace('/', os.sep))
    if not os.path.exists(p):
        missing.append(rel); continue
    h = sha(p)
    if h != digest:
        changed.append((rel, digest, h))

print('changed', len(changed), 'missing', len(missing))
for rel, a, b in changed[:10]:
    print('  CHG', rel)

# 2) 新增文件里属于登记范围的（StreamingAssets 下的）
man = json.load(open(r'D:\Yx\WOR\_docs\build154\install_manifest.json', encoding='utf-8'))
new_entries = []
for e in man:
    rel = 'Watcher of Realms_Data/StreamingAssets/' + e['rel']
    if rel not in files:
        new_entries.append((rel, e['sha256']))
print('new to stamp', len(new_entries))

if '--apply' in sys.argv:
    bak = P + '.bak-backport154'
    if not os.path.exists(bak):
        shutil.copy2(P, bak)
    for rel, _, h in changed:
        files[rel] = h
    for rel, h in new_entries:
        files[rel] = h
    doc['revision'] = doc.get('revision', 0) + 1
    doc['backport154'] = {'applied': time.strftime('%Y-%m-%dT%H:%M:%S'),
                          'tables': 85, 'assets': 552, 'source': '1.6.54.853.1'}
    json.dump(doc, open(P, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('restamped, revision', doc['revision'], 'total', len(files))
