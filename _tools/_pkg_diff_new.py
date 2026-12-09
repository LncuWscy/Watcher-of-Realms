# -*- coding: utf-8 -*-
"""对比「上一版完整包 zip」与当前源目录（按打包排除规则），列出变更/新增/移除文件。

用法：python _tools/_pkg_diff_new.py <old.zip>
"""
import io
import os
import sys
import zipfile
import zlib

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _pkg_new

OLD = sys.argv[1] if len(sys.argv) > 1 else r"E:\Yx\新建文件夹\Watcher of Realms 完整包 20261204.zip"


def crc_of(p):
    h = 0
    with io.open(p, "rb") as f:
        while True:
            b = f.read(4 * 1024 * 1024)
            if not b:
                break
            h = zlib.crc32(b, h)
    return h & 0xFFFFFFFF


def main():
    z = zipfile.ZipFile(OLD)
    old = {i.filename: (i.CRC, i.file_size) for i in z.infolist()}
    print("旧包条目 %d" % len(old))
    cur = {}
    for dp, dn, fn in os.walk(_pkg_new.ROOT):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, _pkg_new.ROOT).replace(os.sep, "/")
            if _pkg_new.excluded(rel):
                continue
            cur[rel] = (p, os.path.getsize(p))
    changed, added = [], []
    for rel, (p, sz) in cur.items():
        if rel not in old:
            added.append((rel, sz))
            continue
        ocrc, osz = old[rel]
        if sz != osz or crc_of(p) != ocrc:
            changed.append((rel, sz, osz))
    removed = [r for r in old if r not in cur]
    print("变更 %d / 新增 %d / 移除 %d" % (len(changed), len(added), len(removed)))
    for tag, rows in (("CHG", [(r, s, o) for r, s, o in changed]),
                      ("ADD", [(r, s, 0) for r, s in added])):
        for r, s, o in sorted(rows, key=lambda x: -x[1]):
            print("  %s %9.1f KB (%d->%d) %s" % (tag, s / 1024.0, o, s, r))
    for r in sorted(removed):
        print("  DEL %s" % r)


if __name__ == "__main__":
    main()
