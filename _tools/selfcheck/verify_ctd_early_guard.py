# -*- coding: utf-8 -*-
"""回归：CTD 早期安全桩必须在游戏 spawn 阶段就挂载（抢在 main.lua 之前）。

客户 dump（Watcher of Realms.exe.12964.dmp）两次真实 traceback：
    main.lua:108 -> UIStatic.ShowUI:380 -> mtCTDData -> CTDData.ctor:38
    -> SetMatchState:331 -> 0xC0000005 -> 卡在加载条 64%。
握手后投喂的桩来不及：ShowUI 在游戏启动早期就跑。
所以 launch() 必须在 spawn 后立即挂 ctd_early_guard.js（hook LuaEnv.Tick，
第一次 Tick 立桩后自动停，不留常驻 hook）。

用法：python _tools/selfcheck/verify_ctd_early_guard.py
"""
import io, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TOOLS = os.path.join(ROOT, "_tools")
fails = []
def check(name, cond, detail=""):
    print("   [%s] %-44s %s" % ("OK" if cond else "!!", name, detail))
    if not cond: fails.append(name)

def main():
    sys.stdout.reconfigure(encoding="utf-8")
    print("① 早期桩脚本本身")
    path = os.path.join(TOOLS, "ctd_early_guard.js")
    check("ctd_early_guard.js 存在", os.path.isfile(path))
    if not os.path.isfile(path):
        print("FAILED"); return 1
    src = io.open(path, encoding="utf-8").read()
    for token in ("GameAssembly.dll", "LuaEnv", "0x1D713C0", "0x24BF020",
                  "Interceptor.attach", "load(", "pcall(",
                  "mtCTDData", "ctd_early", "attachModuleObserver", "onAdded"):
        check("含 %s" % token, token in src)
    # 去掉注释行后，armHooks 之前不应有实际执行 ga().base
    code_before = "\n".join(l for l in src.split("function armHooks")[0]
                            if not l.strip().startswith("//"))
    check("顶层不直接取未加载的 GameAssembly.dll",
          "ga().base" not in code_before)
    # 2026-12-08 复发根因：layout() 漏了 doInvoke/preBroadcast，却对
    # b.add(undefined) 挂 Interceptor -> armHooks 整段抛异常被吞 -> 桩没装 -> 卡64%。
    check("layout 含 doInvoke", "doInvoke:" in src)
    check("layout 含 preBroadcast", "preBroadcast:" in src)
    # armed=true 必须在 ga() 成功之后（在 try 之前锁死会让 onAdded 回调被吞）。
    ah = src[src.index("function armHooks"):]
    seg = ah[:ah.index("var b = ga().base")]
    check("armed 不在 ga() 之前锁死", "armed = true" not in seg)

    print()
    print("② launch() 必须在 spawn 阶段挂载早期桩")
    wm = io.open(os.path.join(TOOLS, "wor_migrated.py"), encoding="utf-8").read()
    # 定位 launch 函数体（到 server.launch_pid=launch 为止）
    i = wm.index("def launch(device):")
    j = wm.index("server.launch_pid=launch", i)
    body = wm[i:j]
    check("launch() 里加载 ctd_early_guard.js", "ctd_early_guard.js" in body)
    check("挂在 dlc_loopback 同一 session 后",
          body.index("ctd_early_guard.js") > body.index("dlc_loopback.js")
          if "dlc_loopback.js" in body else False)
    check("挂载失败仍继续（不连累游戏）", "早期桩挂载失败（继续）" in body)

    print()
    if fails:
        print("FAILED（%d 项）" % len(fails))
        for f in fails: print("   -", f)
        return 1
    print("ALL PASS")
    return 0

if __name__ == "__main__":
    sys.exit(main())
