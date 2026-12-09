# -*- coding: utf-8 -*-
"""改过 WOR_Offline/ 下的文件后，把 dlc-delivery.json 里的 sha256 重新盖章。

【为什么需要】
  _tools/dlc_delivery.preflight() 会逐个比对清单里 2128 个文件的 sha256，
  任何一个不符就 ValueError('DLC delivery file changed: ...')，
  启动器直接 exit(1) —— 表现就是「点启动服务端，进程立刻退出，进不去游戏」。

  改代码本身没问题，漏了重新盖章才是问题。

用法：
    python _tools/dlc_restamp.py            # 盖章
    python _tools/dlc_restamp.py --check    # 只看哪些不符，不写
"""
from pathlib import Path
import hashlib
import json
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
MARKER = ROOT / 'dlc-delivery.json'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv):
    sys.stdout.reconfigure(encoding='utf-8')
    report = json.loads(MARKER.read_text(encoding='utf-8'))
    files = report.get('files') or {}
    stale = []
    for name, want in files.items():
        path = ROOT / name
        if not path.is_file():
            stale.append((name, want, 'MISSING'))
            continue
        got = sha256(path)
        if got != want:
            stale.append((name, want, got))
    for name, want, got in stale:
        print('%-52s %s -> %s' % (name, want[:12], got[:12]))
    if not stale:
        print('清单一致（%d 个文件），无需盖章' % len(files))
        return 0
    if '--check' in argv:
        print('共 %d 个文件不符（--check 不写盘）' % len(stale))
        return 1
    backup = MARKER.with_name(MARKER.name + '.bak_restamp_' + time.strftime('%Y%m%d_%H%M%S'))
    shutil.copy2(MARKER, backup)
    for name, _want, got in stale:
        if got != 'MISSING':
            files[name] = got
    MARKER.write_text(json.dumps(report, ensure_ascii=False, indent=1),
                      encoding='utf-8')
    print('已重盖章 %d 个文件，备份：%s' % (len(stale), backup.name))
    if any(got == 'MISSING' for _n, _w, got in stale):
        print('⚠ 有文件缺失，只盖章不会让它能启动 —— 先把文件补回来')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
