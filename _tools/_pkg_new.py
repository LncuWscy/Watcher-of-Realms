# -*- coding: utf-8 -*-
"""新端（作者 139 端）完整包打包器。

★★★ 改本文件或重新打包前，必须先读 D:\\Yx\\WOR\\打包规则.md ★★★
  客户包里只允许「运行游戏必需的文件」+「玩家版基础说明」。
  项目进度.md / procedures/ / _docs 下的开发脚本 / 截图 / 抓包 / 内部文档
  一律不得进包。改完必须 `--list` 核对，再跑 `_pkg_verify_new.py` 校验。

整目录复制 + 明确排除（旧的 include/exclude 白名单随旧端一起删了）。

排除项：
  - 收日志工具（收日志.cmd/.ps1）—— 作者已单独上传夸克，不进游戏包
  - 存档内容（saves/*.json）—— 客户首次启动自动建，不串本机存档
  - 运行期日志/报告/缓存/临时/逆向草稿
  - 根目录 *.bak* 备份、undefined/（Node bugreport 垃圾）
  - （_docs/gm_icons 曾经排除，现已**带上**：见下方 DIR_EXCLUDE 注释）
  - __pycache__ / *.pyc

**不排除** skeleton-entry/（125 个文件在 dlc-delivery.json 盖章清单里，删了客户启动 DLC 校验失败）。

用法：
    python _tools\\_pkg_new.py                 # 生成
    python _tools\\_pkg_new.py --list          # 只列统计
"""
import io
import os
import sys
import time
import zipfile
import zlib

sys.stdout.reconfigure(encoding="utf-8")

ROOT = r"D:\Yx\WOR"
OUT_DIR = r"E:\Yx\新建文件夹"
OUT = os.path.join(OUT_DIR, "Watcher of Realms 完整包 20261208.zip")
STAMP = (2026, 12, 8, 1, 0, 0)

PROBE = 512 * 1024
WORTH = 0.95
SMALL = 256 * 1024

# 整目录名精确排除（相对根）
# WOR 1.6.54 回灌中间产物：真正生效的资源已进 Watcher of Realms_Data/StreamingAssets
# （盖章清单 2178 项），这些是导出草稿，不在盖章清单里，不带进客户包。
_DRAFT_154 = ("allbg", "alpha", "backport154", "build154", "bundle_test", "dragon2",
              "fenwei", "kvout", "new154", "newui", "sheets", "spine", "spine2",
              "stylize", "target", "texout", "texout2", "texout3", "texout4", "texout5")
DIR_EXCLUDE = {
    "saves",            # 存档内容单独清，只留空目录
    "undefined",        # Node bugreport 垃圾
    "_fixpack",         # 独立分发给客户的 DLL 修复工具包（含收日志工具副本），不进游戏本体包
    "_overwrite_pack",  # 本机增量覆盖包暂存目录（重复 DLL/python），不进完整包本体
    "out",              # 1.6.54 语音包导出（两个 1.5GB+ 的 zip/tar.gz 草稿）
    "tools",            # vgmstream 解码工具，制作音频用，客户不需要
    "文档",              # 交接文档，非运行必需
    "_archive_20261207",  # 12/07 清理归档（旧备份/out 草稿，3.3GB）
    "_overwrite_pack",    # 给客户覆盖的差量包（含整份 dll 副本，810MB），中间产物
    "_fixpack_birthday",  # 独立修复工具（生日面板），单独交付
    "_fixpack_import",    # 独立修复工具（存档导入），单独交付
    "%SystemDrive%",      # 误落到工作区里的 Windows 缓存路径，绝不能进包
    # ★★ [打包规则 2026-12-07] 项目内部资料，绝不能进客户包 ★★
    #    详见 D:\Yx\WOR\打包规则.md
    "procedures",       # 踩坑记录 / 经验卡（_inbox.md 等），内部知识库
    "_docs/shots",      # 调试截图
    "_docs/re",         # 逆向笔记
    "_docs/fastidious", # 维基抓取数据
    "_docs/gameplain",  # 抓包明文
    "_docs/gmfix_pack_files",  # 旧修复包素材
    "_docs/gm_backup",  # GM 备份
    # ★ [阶段587] _docs/gm_icons 从排除名单里移除了。
    #   当初排除的理由是「80MB，运行期可重建」——但重建的代价是**每张图 8 秒**：
    #   gm_service 未命中缓存时另起子进程抽（避免服务端常驻 950MB 图集），
    #   子进程每次都要重新 load 图集。客户包没带缓存 -> 首次打开任意面板
    #   一屏几十张全部未命中 -> 面板转圈几十秒到几分钟（客户反馈的正是这个）。
    #   缓存不在 dlc-delivery.json 盖章清单里，带上只是多 80MB，preflight 不受影响。
}
# 文件名精确排除（任意层级）
NAME_EXCLUDE = {
    "收日志.cmd", "收日志.ps1",       # 单独上传夸克
    "WOR_修复覆盖包_20261206晚.zip",   # 本机做的增量修复包，不属于完整包本体
    "save.json", "save.json.tmp",      # 存档
    # ★★ [打包规则 2026-12-07] 项目内部资料，绝不能进客户包 ★★
    "项目进度.md",      # 项目目标/待办/客户反馈，最高优先级排除
    "打包规则.md",      # 这份打包规则本身也是内部文档
    "打包提示词.md",    # 给 AI 的打包提示词，内部文档
    "bare-probe.txt", "bare-probe.log",
    "envcheck.txt", "missing-dll.txt",
    "asset_diff.json", "asset_diff.py",
    "launcher.lock",
    # 本机启动日志/截图（工作端残留，客户运行期自建；均不在 DLC 盖章清单）
    "launch_out.txt", "launch_err.txt", "shot_relaunch.png",
    "dlc-launch-status.json", "dlc-startup-timing.json",
}
# 本机打包工具（不该进客户包）
PKG_TOOL_PREFIX = ("_pkg_new", "_pkg_stage_new", "_pkg_stage_clean",
                   "_pkg_diff_new", "_mkpatch_new", "_pkg_verify_new")
# dlc-delivery.json 必须带：dlc_delivery.preflight() 直接读它校验 2128 个文件，
# 缺了客户启动直接 FileNotFoundError。它本身也记录了自己那份哈希，改过文件后
# 用 dlc_restamp.py 重盖（本包已 --check 通过）。
# 这些目录里的这些东西也排除
DOC_LOG_SUFFIX = (".log", ".out", ".err", ".zip", ".tmp")


def excluded(rel):
    parts = rel.split("/")
    # 目录级
    for d in DIR_EXCLUDE:
        if rel == d or rel.startswith(d + "/"):
            return True
    # __pycache__ / pyc
    if "__pycache__" in parts or rel.endswith((".pyc", ".pyo")):
        return True
    base = parts[-1]
    # 本机打包工具（_tools/_pkg_*.py）
    if len(parts) == 2 and parts[0] == "_tools" and base.startswith(PKG_TOOL_PREFIX):
        return True
    # 精确文件名
    if base in NAME_EXCLUDE:
        return True
    # 任意层级 *.bak*（cfg469.json.bak-pre154 这种藏在子目录里的也要排）
    if ".bak" in base:
        return True
    # _docs 根日志/报告/压缩包 + bugreport_* 临时目录
    if len(parts) == 2 and parts[0] == "_docs" and base.endswith(DOC_LOG_SUFFIX):
        return True
    if len(parts) >= 2 and parts[0] == "_docs" and parts[1].startswith("bugreport_"):
        return True
    # 根 _bugreport_* 临时目录
    if parts[0].startswith("_bugreport_"):
        return True
    # _docs 备份目录 / 抓包目录 / 探针脚本 / 本机启动残留
    if len(parts) >= 2 and parts[0] == "_docs" and (
            parts[1].startswith("bak_") or parts[1] == "gameplain" or
            parts[1].startswith("muf.bak-") or parts[1] in _DRAFT_154):
        return True
    if len(parts) == 2 and parts[0] == "_docs" and (
            base.startswith("_dragon_") or base.startswith("_twins_") or
            base.startswith("cust_shot") or base.startswith("launch_") or
            base in ("launcher.lock", "envcheck.txt", "missing-dll.txt")):
        return True
    # ★★ [打包规则 2026-12-07] _docs 根目录下的开发脚本一律不进包 ★★
    #   _docs 里真正要给客户的是**子目录**（dlc-full-config / skeleton-entry /
    #   gm_icons / certs / cfg469 / muf / dlc-compatible-rows 等），
    #   而根目录散落的 .py/.png/.json 全是逆向/导表/抓包/调试脚本（实测 578 个 .py），
    #   玩家一个都用不上。只按「根目录 + 这些扩展名」排除，不会误伤子目录。
    if len(parts) == 2 and parts[0] == "_docs" and base.endswith(
            (".py", ".pyc", ".png", ".jpg", ".jpeg", ".webp", ".bin",
             ".json", ".txt", ".log", ".out", ".err", ".html", ".md")):
        # 例外：运行期硬依赖的根级 json（proto2.py / cdat_fields / role_init 等）。
        # 这些不在 dlc-delivery 盖章清单里，但服务端启动直接 open 它们，缺了就
        # DLC_DELIVERY_FAILED: NoneType object is not iterable。
        DOCS_ROOT_RUNTIME = {
            "proto2.json", "proto_all.json", "cdat_fields.json", "cdat_getters.json",
            "role_init_fields.json", "role_init_spec.json", "sc_specs.json",
            "sc_specs_auto.json", "struct_defs.json", "sdp_structs.json",
        }
        if base in DOCS_ROOT_RUNTIME:
            return False
        return True
    # DownloadCache 缓存
    if parts[0] == "DownloadCache" and len(parts) > 1:
        return True
    return False


def probe_ratio(path):
    try:
        with io.open(path, "rb") as f:
            head = f.read(PROBE)
    except OSError:
        return 1.0
    if not head:
        return 1.0
    c = zlib.compressobj(6, zlib.DEFLATED, -15)
    return len(c.compress(head) + c.flush()) / float(len(head))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--list" in sys.argv or "--dry" in sys.argv
    # 可指定已按入选清单清好的暂存目录作为源；不指定则从 ROOT 现选现排
    src_root = os.path.abspath(args[0]) if args else ROOT
    staged = os.path.normcase(src_root) != os.path.normcase(ROOT)

    items = []
    for dp, dn, fn in os.walk(src_root):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, src_root).replace(os.sep, "/")
            if not staged and excluded(rel):
                continue
            try:
                sz = os.path.getsize(p)
            except OSError:
                continue
            items.append((sz, rel, p))
    items.sort(key=lambda x: -x[0])
    total = sum(i[0] for i in items)
    print("入选 %d 个文件 / %.2f GB" % (len(items), total / 1073741824.0))
    print("输出:", OUT)
    print("排除: 收日志工具 / 存档 / 日志报告缓存 / 回灌草稿 / out / tools / __pycache__ / *.bak")
    if dry:
        return 0

    os.makedirs(OUT_DIR, exist_ok=True)
    if os.path.exists(OUT):
        os.remove(OUT)

    t0 = time.time()
    st_n = st_b = df_n = df_b = done = 0
    last = 0.0
    errs = []
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, allowZip64=True,
                         compresslevel=6) as z:
        for idx, (sz, rel, p) in enumerate(items):
            if sz >= SMALL:
                r = probe_ratio(p)
                method = zipfile.ZIP_STORED if r >= WORTH else zipfile.ZIP_DEFLATED
                tag = "store" if method == zipfile.ZIP_STORED else "deflate %.0f%%" % (r * 100)
            else:
                method, tag = zipfile.ZIP_DEFLATED, "small"
            zi = zipfile.ZipInfo.from_file(p, rel)
            zi.compress_type = method
            zi.date_time = STAMP
            try:
                with io.open(p, "rb") as s, z.open(zi, "w") as d:
                    while True:
                        chunk = s.read(4 * 1024 * 1024)
                        if not chunk:
                            break
                        d.write(chunk)
            except OSError as e:
                errs.append("%s : %r" % (rel, e))
                print("  !! 跳过", rel, e)
                continue
            done += sz
            if method == zipfile.ZIP_STORED:
                st_n += 1
                st_b += sz
            else:
                df_n += 1
                df_b += sz
            now = time.time()
            if now - last > 20.0 or idx == len(items) - 1:
                last = now
                el = now - t0
                print("  [%5.1f%%] %6.0f/%6.0f MB  %5.1f MB/s  %s  (%s)"
                      % (100.0 * done / total, done / 1048576.0, total / 1048576.0,
                         done / el / 1048576.0 if el else 0, rel[-52:], tag))

    el = time.time() - t0
    osz = os.path.getsize(OUT)
    print()
    print("=" * 66)
    print("打包完成  耗时 %.1f 分钟" % (el / 60.0))
    print("原始 %.2f GB -> %.2f GB (%.1f%%)"
          % (total / 1073741824.0, osz / 1073741824.0, 100.0 * osz / total))
    print("STORED   %d 个 / %.2f GB" % (st_n, st_b / 1073741824.0))
    print("DEFLATED %d 个 / %.2f GB" % (df_n, df_b / 1073741824.0))
    print("输出     %s" % OUT)
    if errs:
        print("!! %d 个文件读取失败" % len(errs))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
