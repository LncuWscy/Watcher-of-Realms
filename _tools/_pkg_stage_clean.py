# -*- coding: utf-8 -*-
"""把暂存目录里「不在打包入选清单」的文件删掉（实测后清理运行产物）。"""
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _pkg_new

ROOT = _pkg_new.ROOT
DST = sys.argv[1] if len(sys.argv) > 1 else r"E:\_pkg_stage_new"


def main():
    removed = []
    for dp, dn, fn in os.walk(DST, topdown=False):
        for f in fn:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, DST).replace(os.sep, "/")
            if _pkg_new.excluded(rel) or not os.path.isfile(os.path.join(ROOT, *rel.split("/"))):
                os.remove(p)
                removed.append(rel)
        # 清空目录（保留运行期要写入的空目录由 staging 脚本重建）
        try:
            if not os.listdir(dp):
                os.rmdir(dp)
        except OSError:
            pass
    print("删除 %d 个非入选文件" % len(removed))
    for r in removed[:20]:
        print("  -", r)
    # 重建运行期写入用的空目录
    for d in ("saves", "_docs/shots", "_docs/gameplain", "_docs/gameenc",
              "_docs/re", "_docs/gm_backup", "_docs/gm_icons"):
        os.makedirs(os.path.join(DST, *d.split("/")), exist_ok=True)
    n = sum(len(fn) for _dp, _dn, fn in os.walk(DST))
    print("剩余文件数:", n)


if __name__ == "__main__":
    main()
