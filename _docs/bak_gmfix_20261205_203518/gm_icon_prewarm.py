# -*- coding: utf-8 -*-
"""把 GM 面板会用到的图标一次性铺满磁盘缓存（独立进程，不占服务端内存）。

为什么要有这个脚本
------------------
gm_service._icon() 未命中缓存时是**另起子进程**抽的（避免服务端常驻 950MB 图集）。
子进程每次都要重新 load 整个图集，实测**单张 8 秒**；而面板一屏几十张图标，
只要缓存缺一批，打开面板就是几十秒的转圈。热起来之后单张只要 0.04 秒。

所以：一次性把目录里所有会被引用的精灵铺进 _docs/gm_icons，
之后 _icon() 走的是 0.1ms 的磁盘命中，不再起子进程。

用法：
    python _tools/gm_icon_prewarm.py            # 只补缺的
    python _tools/gm_icon_prewarm.py --all      # 全量重铺
    python _tools/gm_icon_prewarm.py --dry      # 只报数不抽
"""
import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GM = os.path.join(ROOT, "_gm")
sys.path.insert(0, GM)
sys.path.insert(0, os.path.join(ROOT, "WOR_Offline", "server"))
os.chdir(ROOT)

import gm_icons  # noqa: E402
import gm_actions  # noqa: E402


def catalog_icons():
    """面板真正会请求的精灵名（和前端 iconEl 用的是同一批字段）。"""
    names = set()
    for fn in ("_items", "_heroes", "_equips", "_artifacts", "_skins",
               "_suits", "_camp_skins", "_hero_shapes", "_soldiers"):
        f = getattr(gm_actions, fn, None)
        if not callable(f):
            continue
        try:
            rows = f()
        except Exception as e:  # noqa: BLE001
            print("  [skip] %s: %r" % (fn, e))
            continue
        if isinstance(rows, dict):
            rows = list(rows.values())
        for r in rows or []:
            if isinstance(r, dict):
                for k in ("icon", "suitIcon", "headIcon"):
                    if r.get(k):
                        names.add(str(r[k]))
    return names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="连已缓存的也重抽")
    ap.add_argument("--dry", action="store_true", help="只报数")
    args = ap.parse_args()

    t0 = time.time()
    idx = gm_icons.index()
    print("索引 %d 条 / 缓存 %d 张 / 载入耗时 %.2fs"
          % (len(idx), sum(1 for _ in gm_icons.CACHE_DIR.glob("*.png")),
             time.time() - t0))

    want = catalog_icons()
    known = sorted(n for n in want if n in idx)
    unknown = sorted(n for n in want if n not in idx)
    todo = known if args.all else [n for n in known if not gm_icons.cached_path(n)]

    print("目录引用 %d 张 / 索引里没有 %d 张（这些永远只能给占位图）"
          % (len(want), len(unknown)))
    print("待抽 %d 张" % len(todo))
    if args.dry or not todo:
        return 0

    # 同一图集连续抽，_env 的 LRU 不会来回换（换一次就是重新 load 950MB）
    todo.sort(key=lambda n: (gm_icons.BUNDLE_PRIORITY.get(idx[n], 99), n))

    done = fail = 0
    t = time.time()
    for i, name in enumerate(todo, 1):
        if gm_icons.extract(name):
            done += 1
        else:
            fail += 1
        if i % 25 == 0 or i == len(todo):
            el = time.time() - t
            eta = el / i * (len(todo) - i)
            print("  %4d/%d  成功 %d 失败 %d  %.1fs  ETA %.0fs"
                  % (i, len(todo), done, fail, el, eta), flush=True)

    print("完成：新增 %d 张，失败 %d 张，总耗时 %.1fs" % (done, fail, time.time() - t))
    if fail:
        print("失败的多半是「索引里有、图集里没有」的老 id —— 面板会走占位图，不影响使用。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
