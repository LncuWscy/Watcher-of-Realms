# -*- coding: utf-8 -*-
"""重新盖章：把改动过的文件哈希同步进 dlc-delivery.json（revision 保持 1）。"""
import os, sys, json, hashlib, shutil

ROOT = r'D:\Yx\WOR'
P = os.path.join(ROOT, 'dlc-delivery.json')
doc = json.load(open(P, encoding='utf-8'))
files = doc['files']

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

changed = []
for rel, digest in list(files.items()):
    p = os.path.join(ROOT, rel.replace('/', os.sep))
    if not os.path.exists(p):
        print('MISSING', rel); continue
    h = sha(p)
    if h != digest:
        changed.append((rel, digest, h))

print('changed', len(changed))
for rel, a, b in changed:
    print('  ', rel)

if '--apply' in sys.argv and changed:
    bak = P + '.bak-restamp'
    if not os.path.exists(bak):
        shutil.copy2(P, bak)
    for rel, a, b in changed:
        files[rel] = b
    doc['revision'] = 1
    json.dump(doc, open(P, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('restamped', len(changed), 'revision', doc['revision'])