# -*- coding: utf-8 -*-
import os, sys, json, hashlib
BASE = r'D:\Yx\WOR\_docs\build154'
TREE = os.path.join(BASE, '_tree')
man = []
for dirpath, _, filenames in os.walk(TREE):
    for fn in filenames:
        p = os.path.join(dirpath, fn)
        rel = os.path.relpath(p, TREE).replace('\\', '/')
        man.append({'rel': rel, 'size': os.path.getsize(p),
                    'sha256': hashlib.sha256(open(p,'rb').read()).hexdigest()})
man.sort(key=lambda e: e['rel'])
json.dump(man, open(os.path.join(BASE, 'install_manifest.json'),'w',encoding='utf-8'),
          ensure_ascii=False, indent=1)
print('manifest entries', len(man))
print('total MB', round(sum(e['size'] for e in man)/1048576,1))

INSTALL = r'''# -*- coding: utf-8 -*-
"""把 1.6.54 内容回灌装进 WOR 离线端（只增不改旧表以外的文件）。

用法：
  python install_154.py --dry      只报会改什么
  python install_154.py            实际安装（覆盖前备份为 .bak154）
  python install_154.py --verify   校验已装文件哈希
"""
import os, sys, json, hashlib, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('WOR_ROOT') or os.path.abspath(os.path.join(HERE, '..', '..'))
SA = os.path.join(ROOT, 'Watcher of Realms_Data', 'StreamingAssets')
TREE = os.path.join(HERE, '_tree')
MAN = os.path.join(HERE, 'install_manifest.json')


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def main():
    dry = '--dry' in sys.argv
    verify = '--verify' in sys.argv
    man = json.load(open(MAN, encoding='utf-8'))
    add = chg = same = miss = bad = 0
    for e in man:
        src = os.path.join(TREE, e['rel'].replace('/', os.sep))
        dst = os.path.join(SA, e['rel'].replace('/', os.sep))
        if not os.path.exists(src):
            print('MISSING SRC', e['rel']); miss += 1; continue
        if verify:
            if not os.path.exists(dst):
                print('NOT INSTALLED', e['rel']); bad += 1; continue
            if sha(dst) != e['sha256']:
                print('HASH MISMATCH', e['rel']); bad += 1
            continue
        if os.path.exists(dst):
            if sha(dst) == e['sha256']:
                same += 1; continue
            chg += 1
        else:
            add += 1
        if dry:
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst):
            shutil.copy2(dst, dst + '.bak154')
        shutil.copy2(src, dst)
    if verify:
        print('verify: bad=%d' % bad)
        return 0 if bad == 0 else 1
    print('add=%d change=%d same=%d missing=%d%s' % (add, chg, same, miss, ' (dry)' if dry else ''))
    if not dry:
        print('done. 被覆盖的原文件备份后缀 .bak154')
    return 0


if __name__ == '__main__':
    sys.exit(main())
'''
open(os.path.join(BASE, 'install_154.py'), 'w', encoding='utf-8').write(INSTALL)
print('wrote install_154.py')
