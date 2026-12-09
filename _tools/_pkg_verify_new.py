# -*- coding: utf-8 -*-
"""新端完整包校验：条目数/关键件/中文名/垃圾残留/CRC/盖章完整性/排除项。
用法：python _tools/_pkg_verify_new.py [zip]
"""
import hashlib
import io
import os
import sys
import zipfile

sys.stdout.reconfigure(encoding="utf-8")
OUT = sys.argv[1] if len(sys.argv) > 1 else r"E:\Yx\新建文件夹\Watcher of Realms 完整包 20261204.zip"

MUST = [
    "Watcher of Realms.exe", "GameAssembly.dll", "UnityPlayer.dll",
    "UnityCrashHandler64.exe", "WORServer.exe", "manifest.json", "launcher.json",
    "启动游戏.cmd", "一键启动.cmd", "首次安装_离线.cmd", "使用说明.md",
    "dlc-delivery.json",
    "_portable/python/python.exe", "_portable/pathmap.py",
    "_tools/wor_play.py", "_tools/dualsrv_spawn.py", "_tools/dlc_delivery.py",
    "_tools/_portroot.py", "_tools/netfix.py", "_tools/certfix.py",
    "_gm/gm_service.py", "WOR_Offline/server/handlers.py",
    "WOR_Offline/server/cfg469.json",
    "Watcher of Realms_Data/StreamingAssets/Document/Document.unity3d",
    # 阶段587：gm_icons 缓存必须带，否则客户 GM 面板首屏转圈几十秒
    "_docs/gm_icons/.index.json",
    # 12/07：服务端 proto2.py 直接 open <root>/_docs/proto2.json，缺了启动 DLC_DELIVERY_FAILED
    "_docs/proto2.json", "_docs/proto_all.json", "_docs/cdat_fields.json",
    # 阶段588：18 个 VC++/DirectX 运行库，客户缺 DLL 进不去
    "d3dx9_35.dll", "msvcr120.dll", "vcruntime140.dll",
]
FORBID = ["收日志.cmd", "收日志.ps1", "saves/save.json",
          "_fixpack/", "_docs/bak_", "_bugreport_",
          "dlc-delivery.json.bak", "__pycache__/", ".pyc"]


def main():
    z = zipfile.ZipFile(OUT)
    names = z.namelist()
    nset = set(names)
    print("大小 %.2f GB  条目 %d  解压后 %.2f GB"
          % (os.path.getsize(OUT) / 1073741824.0, len(names),
             sum(i.file_size for i in z.infolist()) / 1073741824.0))
    bad = 0
    print("\n== 关键条目 ==")
    for m in MUST:
        ok = m in nset
        print("  [%s] %s" % ("OK  " if ok else "FAIL", m))
        if not ok:
            bad += 1
    print("\n== 必须排除 ==")
    for f in FORBID:
        hit = [n for n in names if n.startswith(f) or n == f or (f == ".pyc" and n.endswith(".pyc"))]
        ok = not hit
        print("  [%s] %s%s" % ("OK  " if ok else "FAIL", f,
                              ("  命中:" + str(hit[:3])) if hit else ""))
        if not ok:
            bad += 1
    print("\n== 中文名 UTF-8 flag ==")
    for n in ("启动游戏.cmd", "一键启动.cmd", "首次安装_离线.cmd", "使用说明.md"):
        if n in nset:
            fl = bool(z.getinfo(n).flag_bits & 0x800)
            print("  %-22s utf8flag=%s %s" % (n, fl, "OK" if fl else "FAIL"))
            if not fl:
                bad += 1
    print("\n== CRC 全量 ==")
    t = z.testzip()
    print("  " + ("OK" if t is None else "FAIL " + t))
    if t is not None:
        bad += 1
    print("\n== SHA256 ==")
    h = hashlib.sha256()
    with io.open(OUT, "rb") as f:
        while True:
            b = f.read(4 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    sha = h.hexdigest()
    print("  " + sha)
    io.open(OUT + ".sha256", "w", encoding="utf-8").write(
        "%s  %s\n" % (sha, os.path.basename(OUT)))
    print("\n结果: %s" % ("全部通过" if bad == 0 else "FAIL %d" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
