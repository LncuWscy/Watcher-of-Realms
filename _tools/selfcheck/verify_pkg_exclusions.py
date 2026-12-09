# -*- coding: utf-8 -*-
"""回归：打包排除规则不得把开发资料打进客户包。

规则见 D:\\Yx\\WOR\\打包规则.md。改 _pkg_new.py 后必须跑本脚本。
"""
import sys, os
sys.path.insert(0, r"D:\Yx\WOR\_tools")
import importlib.util
spec = importlib.util.spec_from_file_location("pkg", r"D:\Yx\WOR\_tools\_pkg_new.py")
m = importlib.util.module_from_spec(spec)
sys.argv = ["pkg", "--list"]
try:
    spec.loader.exec_module(m)
except SystemExit:
    pass

# 直接调 excluded() 判定
must_exclude = [
    "项目进度.md", "打包规则.md", "procedures/_inbox.md",
    "_docs/gen_hero4.py", "_docs/hash_final.py", "_docs/asset_diff.json",
    "_docs/shots/w_pw_x.png", "_docs/bare-probe.txt", "_docs/fastidious/hero_overrides.json",
    "WOR_Offline/server/cfg469.json.bak-pre154",
    "_overwrite_pack/GameAssembly.dll", "_fixpack/files/x.py",
    "WOR_修复覆盖包_20261206晚.zip",
]
must_keep = [
    "Watcher of Realms.exe", "GameAssembly.dll", "UnityPlayer.dll",
    "dlc-delivery.json", "_portable/python/python.exe",
    "_docs/dlc-full-config/bootstrap.lua",
    "_docs/skeleton-entry/client.lua",
    "_docs/gm_icons/.index.json",
    "_docs/certs/gsdk.crt",
    "WOR_Offline/server/handlers.py",
    "一键启动.cmd", "使用说明.md",
]
print("=== must exclude (should all be True) ===")
bad = 0
for p in must_exclude:
    r = m.excluded(p)
    print(("OK   " if r else "FAIL ") + p)
    if not r: bad += 1
print("=== must keep (should all be False) ===")
for p in must_keep:
    r = m.excluded(p)
    print(("OK   " if not r else "FAIL ") + p)
    if r: bad += 1
print()
print("FAILURES:", bad)
sys.exit(1 if bad else 0)
