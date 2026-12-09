# -*- coding: utf-8 -*-
"""裸启动探针：不经过启动器、不注入 frida、不起服务端，只把游戏拉起来看它能不能活下去。

为什么要这个：客户报 0xC0000005（访问冲突崩溃）时，到底是
  (a) 游戏在这台机器上一启动就崩（环境问题：加速器 / 杀软 / 显卡驱动 / 运行库版本冲突）
  (b) 还是我们的启动链（frida 注入）把它弄崩了
光看日志分不出来。这里把启动链整条去掉，只留游戏本体。

结论怎么读：
  · 裸启动也崩 → 环境问题，跟我们的补丁无关，先关加速器 / 加白名单
  · 裸启动正常 → 是我们的 frida 注入在他机器上崩，走另一条修法

用法：python _tools/bare_probe.py [秒数]
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / '_docs'
EXE = ROOT / 'Watcher of Realms.exe'
LOG = DOCS / 'bare-probe.log'
REPORT = DOCS / 'bare-probe.txt'

# 会在游戏进程里挂 hook 的程序 —— 它们的注入是 0xC0000005 的常见来源。
# 重点：加速器（UU/迅游/雷神）会给 ws2_32 打 LSP/驱动级 hook，而我们的
# dlc_loopback.js 也 hook ws2_32 的 connect/WSAConnect 去改写目标地址。
# 两个 inline hook 叠在同一个函数上，就是 0xC0000005 访问冲突。
HOOKERS = {
    'uu': 'UU加速器（网易）',
    'uuyc': 'UU加速器',
    'netbooster': '网络加速器',
    'neteasenet': '网易网络组件',
    'gamebooster': '游戏加速器',
    'xunyou': '迅游加速器',
    'leigod': '雷神加速器',
    'razer': '雷蛇驱动（含覆盖层）',
    'rtss': 'RTSS 帧率叠加',
    'msi afterburner': 'MSI 超频/叠加',
    'afterburner': 'MSI 超频/叠加',
    'overwolf': 'Overwolf 覆盖层',
    'discord': 'Discord 覆盖层',
    'obs': 'OBS 采集钩子',
    'fraps': 'Fraps 叠加',
    'cheatengine': 'Cheat Engine',
    'xigncode': '反作弊',
    'tenprotect': 'TP 反作弊',
    'steam++': 'Steam++ 工具',
    'watt': 'Watt Toolkit',
}
SECONDS = int(sys.argv[1]) if len(sys.argv) > 1 else 45


def running_processes():
    try:
        out = subprocess.run(
            ['powershell', '-NoProfile', '-Command',
             'Get-Process | Select-Object -ExpandProperty ProcessName'],
            capture_output=True, encoding='utf-8', errors='replace', timeout=30)
        return [line.strip() for line in (out.stdout or '').splitlines() if line.strip()]
    except Exception:
        return []


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    if not EXE.is_file():
        print('找不到 %s' % EXE)
        return 2
    DOCS.mkdir(parents=True, exist_ok=True)
    LOG.unlink(missing_ok=True)

    procs = running_processes()
    hits = {}
    for name in procs:
        low = name.lower()
        for key, label in HOOKERS.items():
            if key in low:
                hits.setdefault(label, set()).add(name)
    suspicious = sorted('%s (%s)' % (label, ', '.join(sorted(names)))
                        for label, names in hits.items())
    print('可能挂钩游戏进程的程序：')
    if suspicious:
        for item in suspicious:
            print('    - %s' % item)
        print('')
        print('    ★ 加速器/覆盖层会和本启动器争抢 ws2_32 的 hook，')
        print('      是 0xC0000005 访问冲突的头号原因。先彻底退出它们再试。')
    else:
        print('    （没发现）')
    print('')
    print('直接启动游戏（不经过启动器、不注入任何东西），观察 %d 秒 ...' % SECONDS)

    started = time.time()
    proc = subprocess.Popen([str(EXE), '-logFile', str(LOG)], cwd=str(ROOT))
    code = None
    for _ in range(SECONDS * 10):
        time.sleep(0.1)
        code = proc.poll()
        if code is not None:
            break

    elapsed = round(time.time() - started, 1)
    if code is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        verdict = 'SURVIVED'
        print('')
        print('[结果] 活了 %d 秒没崩 —— 游戏本体在这台机器上是好的。' % SECONDS)
        print('        那就是启动器的注入把它弄崩的，把这份报告发管理员。')
    else:
        verdict = 'CRASHED'
        print('')
        print('[结果] %s 秒就退出了，退出码 0x%08X' % (elapsed, int(code) & 0xFFFFFFFF))
        if (int(code) & 0xFFFFFFFF) == 0xC0000005:
            print('        访问冲突崩溃 —— 游戏本体自己就崩，跟补丁无关。')
            if suspicious:
                print('        上面列出的程序正在挂钩这个游戏，先把它们彻底退出再试一次。')
            else:
                print('        常见原因：杀软注入、显卡驱动、系统运行库版本冲突。')
        elif (int(code) & 0xFFFFFFFF) == 0xC0000135:
            print('        缺 DLL —— 运行库没装齐。')
        elif (int(code) & 0xFFFFFFFF) == 0:
            print('        退出码 0 = 游戏自己正常退出（不是崩溃）。')
            print('        裸启动没有服务端，游戏连不上就会在登录界面停留一会儿后主动退出，')
            print('        这是正常的 —— 说明游戏本体在这台机器上能起来。')
            print('        要判断能不能进游戏，请用「一键启动」（会起服务端）。')
        else:
            print('        未知退出码，看报告里的日志尾部。')

    try:
        tail = LOG.read_text(encoding='utf-8', errors='replace').splitlines()[-40:]
    except OSError:
        tail = ['（没有日志 —— 进程可能根本没跑起来）']

    rows = ['verdict=%s' % verdict,
            'exit_code=%s' % (('0x%08X' % (int(code) & 0xFFFFFFFF)) if code is not None else 'alive'),
            'elapsed_seconds=%s' % elapsed,
            'root=%s' % ROOT,
            'suspicious_processes=%s' % (', '.join(suspicious) or 'none'),
            '', '--- bare-probe.log 尾部 ---', *tail]
    try:
        REPORT.write_text('\n'.join(rows), encoding='utf-8')
        print('')
        print('报告已写 %s（收日志会带走）' % REPORT)
    except OSError:
        pass
    return 0 if code is None else 1


if __name__ == '__main__':
    sys.exit(main())
