# -*- coding: utf-8 -*-
"""新端「上一版完整包 → 当前」升级补丁包：解压覆盖到游戏根目录即可。

对比旧完整包 zip 与当前源目录（按 _pkg_new.excluded 规则），
把内容变更 + 新增的文件打进补丁包；删除项无法靠覆盖实现，忽略。

用法：
    python _tools\\_mkpatch_new.py                 # 生成
    python _tools\\_mkpatch_new.py --list          # 只列清单
"""
import hashlib
import io
import json
import os
import sys
import time
import zipfile
import zlib

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _pkg_new

OLD = r"E:\Yx\新建文件夹\Watcher of Realms 完整包 20261204.zip"
OUT_DIR = r"E:\Yx\新建文件夹"
OUT = os.path.join(OUT_DIR, "Watcher of Realms 升级补丁包 20261205.zip")
STAMP = (2026, 12, 5, 23, 0, 0)

README = """Watcher of Realms 升级补丁包 20261205
============================================

【给谁用】
已装过「Watcher of Realms 完整包 20261204」的客户。
没装过的请用网盘上的完整本体包，本补丁不含全部游戏资源。

【怎么用】
1. 关掉游戏和 WORServer.exe（托盘也退干净）。
2. 把本包【全部文件】解压到游戏根目录 —— 直接能看到
   Watcher of Realms.exe 和 WORServer.exe 的那一层。
   弹覆盖提示一律选「是 / 全部替换」。
3. 双击 一键启动.cmd 或 WORServer.exe 即可。

【这次更新了什么】
· 18 个 VC++ / DirectX 运行库：解决部分电脑「提示缺 DLL 进不去」
· 图标缓存：GM 面板首屏从几十秒缩到 1 秒内
· 公会龙 / 双子 Boss 超时结算：伤害正常结算，不再白扣票
· 已有公会仍提示创建：自动恢复，不再重复建会
· GM 装备页显示修复

【不会动】
存档、hosts、证书。覆盖后等于最新版完整包。

【出问题】
用管理员单独发的收日志工具生成 bugreport 发回。
"""


def crc_of(p):
    h = 0
    with io.open(p, "rb") as f:
        while True:
            b = f.read(4 * 1024 * 1024)
            if not b:
                break
            h = zlib.crc32(b, h)
    return h & 0xFFFFFFFF


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    only_list = "--list" in argv
    zold = zipfile.ZipFile(OLD)
    old = {i.filename: (i.CRC, i.file_size) for i in zold.infolist()}

    rows = []
    for dp, dn, fn in os.walk(_pkg_new.ROOT):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, _pkg_new.ROOT).replace(os.sep, "/")
            if _pkg_new.excluded(rel):
                continue
            sz = os.path.getsize(p)
            if rel not in old:
                rows.append((rel, p, sz))
                continue
            ocrc, osz = old[rel]
            if sz != osz or crc_of(p) != ocrc:
                rows.append((rel, p, sz))
    rows.sort()
    total = sum(s for _r, _p, s in rows)
    print("补丁文件 %d 个 / %.1f MB（相对完整包 20261204）" % (len(rows), total / 1048576.0))
    for rel, _p, sz in rows[:40]:
        print("  %9.1f KB  %s" % (sz / 1024.0, rel))
    if len(rows) > 40:
        print("  ... 其余 %d 个" % (len(rows) - 40))
    print("\n输出:", OUT)
    if only_list:
        return 0

    os.makedirs(OUT_DIR, exist_ok=True)
    if os.path.exists(OUT):
        os.remove(OUT)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, allowZip64=True,
                         compresslevel=6) as z:
        for rel, p, _sz in rows:
            zi = zipfile.ZipInfo.from_file(p, rel)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.date_time = STAMP
            with io.open(p, "rb") as f:
                z.writestr(zi, f.read())
        zi = zipfile.ZipInfo("覆盖升级说明.txt")
        zi.compress_type = zipfile.ZIP_DEFLATED
        zi.date_time = STAMP
        z.writestr(zi, b"\xef\xbb\xbf" + README.replace("\n", "\r\n").encode("utf-8"))

    out_sz = os.path.getsize(OUT)
    print("\n已生成 %.1f MB" % (out_sz / 1048576.0))
    with zipfile.ZipFile(OUT) as z:
        bad = z.testzip()
        names = set(z.namelist())
    print("testzip:", bad or "OK")
    print("条目数:", len(names), "(应为 %d)" % (len(rows) + 1))
    # 全量逐字节比对
    mismatch = []
    for rel, p, _sz in rows:
        with zipfile.ZipFile(OUT) as z:
            if z.read(rel) != io.open(p, "rb").read():
                mismatch.append(rel)
    print("全量逐字节:", "OK %d/%d" % (len(rows) - len(mismatch), len(rows)) if not mismatch else "FAIL " + str(mismatch[:5]))
    for m in ("d3dx9_35.dll", "msvcr120.dll", "_gm/gm_web/app.js",
              "_gm/gm_service.py", "WOR_Offline/server/union_handlers.py",
              "dlc-delivery.json", "覆盖升级说明.txt"):
        print("  %-52s %s" % (m, "在" if m in names else "!! 缺失"))
    print("收日志工具在包? " + str(any("收日志" in n for n in names)))

    h = hashlib.sha256()
    with io.open(OUT, "rb") as f:
        while True:
            b = f.read(4 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    sha = h.hexdigest()
    io.open(OUT + ".sha256", "w", encoding="utf-8").write(
        "%s  %s\n" % (sha, os.path.basename(OUT)))
    print("SHA256:", sha)
    return 0 if (not bad and not mismatch and len(names) == len(rows) + 1) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
