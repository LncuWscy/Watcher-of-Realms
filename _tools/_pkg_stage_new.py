# -*- coding: utf-8 -*-
"""按 _pkg_new.excluded 把入选文件复制到 E:\_pkg_stage_new（供自检 + 实测）。"""
import os
import shutil
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _pkg_new

ROOT = _pkg_new.ROOT
DST = sys.argv[1] if len(sys.argv) > 1 else r"E:\_pkg_stage_new"
EMPTY_DIRS = ["saves", "_docs/shots", "_docs/gameplain", "_docs/gameenc", "_docs/re",
              "_docs/gm_backup", "_docs/gm_icons"]


def main():
    if os.path.isdir(DST):
        shutil.rmtree(DST)
    os.makedirs(DST, exist_ok=True)
    t0 = time.time()
    done = cnt = 0
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
            if _pkg_new.excluded(rel):
                continue
            d = os.path.join(DST, *rel.split("/"))
            os.makedirs(os.path.dirname(d), exist_ok=True)
            try:
                shutil.copy2(p, d)
            except OSError as e:
                print("  !! 复制失败", rel, e)
                continue
            cnt += 1
            done += os.path.getsize(p)
        if time.time() - t0 > 30:
            print("  %.1f GB / %d 文件 / %.0fs" % (done / 1073741824.0, cnt, time.time() - t0))
            t0 = time.time() - 30  # 每 30s 打一次
    for d in EMPTY_DIRS:
        os.makedirs(os.path.join(DST, *d.split("/")), exist_ok=True)
    n = sum(len(fn) for _dp, _dn, fn in os.walk(DST))
    print("暂存完成: %d 文件 / %.2f GB / %.1f 分钟" % (n, done / 1073741824.0,
          (time.time() - t0) / 60.0))
    print("目录:", DST)


if __name__ == "__main__":
    main()
