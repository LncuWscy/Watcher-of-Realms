# -*- coding: utf-8 -*-
"""启动前环境自检：把「客户机器上必然失败」的条件在启动前就说清楚。

为什么要有：客户第一次打开就进不去，日志里只有一句
"Owned game exited during login"，看不出原因。实测三个高发原因：
  1. 没装 VC++ 运行库 —— 游戏进程秒退，Unity 连日志都来不及写；
  2. 安装路径含中文/空格 —— tgrpdownloader、sscronet 这类原生库按 ANSI 拼路径；
  3. 游戏目录被复制/杀软隔离，GameAssembly.dll 缺失或大小不对。

本模块只读不写游戏文件，输出一份人话清单，同时把结论写进 _docs/envcheck.txt
（收日志会带走）。任何一项失败都不阻止启动 —— 只是让失败有据可查。
"""
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / '_docs'

# 游戏进程实际依赖的两代运行库：
#   MufSDK.dll  -> msvcp140 / vcruntime140 (+ _1)
#   libgamecore -> msvcp120 / msvcr120
VC_RUNTIME = (
    'msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'concrt140.dll',
    'msvcp140_1.dll', 'msvcp140_2.dll', 'msvcp140_atomic_wait.dll',
    'msvcp140_codecvt_ids.dll', 'msvcp120.dll', 'msvcr120.dll',
    # pthreadVC2.dll -> VC2010；MakeMD5.dll -> VC2008 + d3dx9_35
    'msvcp100.dll', 'msvcr100.dll', 'msvcp110.dll', 'msvcr110.dll',
    'msvcp90.dll', 'msvcr90.dll', 'd3dx9_35.dll',
)
CORE = ('Watcher of Realms.exe', 'UnityPlayer.dll', 'GameAssembly.dll')
EXIT_CODES = {
    0xC0000135: '缺少 DLL（VC++ 运行库没装）',
    0xC000007B: 'DLL 位数不对（32/64 位混装）',
    0xC0000142: 'DLL 初始化失败（运行库版本冲突）',
    0xC0000005: '访问冲突崩溃',
    0xC0000409: '栈保护触发（原生库崩溃）',
}


def _find_dll(name):
    """先找安装目录（应用本地部署），再找系统目录。"""
    local = ROOT / name
    if local.is_file():
        return 'game', local.stat().st_size
    for folder in ('System32', 'SysWOW64'):
        base = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), folder)
        path = os.path.join(base, name)
        if os.path.isfile(path):
            return folder, os.path.getsize(path)
    return None, 0


def decode_exit(code):
    if code is None:
        return '未知'
    code = int(code) & 0xFFFFFFFF
    if code in EXIT_CODES:
        return '%s (0x%08X)' % (EXIT_CODES[code], code)
    if code == 0:
        return '正常退出 (0)'
    return '0x%08X' % code


def check():
    lines = []
    problems = []

    # 1) 路径
    text = str(ROOT)
    non_ascii = [ch for ch in text if ord(ch) > 127]
    if non_ascii:
        problems.append('安装路径含非 ASCII 字符（%s）—— 部分原生库按 ANSI 拼路径会打不开文件，'
                        '建议整个文件夹搬到 D:\\WOR 这类纯英文路径' % ''.join(sorted(set(non_ascii))))
    if ' ' in text:
        problems.append('安装路径含空格 —— 同上，建议搬到无空格路径')
    lines.append('安装路径 : %s' % text)

    # 2) 核心文件
    for name in CORE:
        path = ROOT / name
        if path.is_file():
            lines.append('核心文件 : %-22s %d 字节' % (name, path.stat().st_size))
        else:
            problems.append('缺少核心文件 %s —— 包没解压完整，或被杀软删了' % name)

    # 3) VC 运行库
    missing = []
    for name in VC_RUNTIME:
        where, size = _find_dll(name)
        if where is None:
            missing.append(name)
    if missing:
        problems.append('缺少运行库文件：%s —— 游戏会以 0xC0000135 秒退。'
                        '把这几份 dll 放进游戏目录即可（补丁包已带）'
                        % ', '.join(missing))
    else:
        lines.append('运行库   : 齐全（VC2008/2010/2013/2015-2022 + DX9 都在）')

    # 4) 磁盘
    try:
        free = shutil.disk_usage(str(ROOT)).free
        lines.append('剩余空间 : %.1f GB' % (free / 1073741824.0))
        if free < 2 * 1073741824:
            problems.append('安装盘剩余空间不足 2 GB —— 存档与缓存写不进去')
    except OSError:
        pass

    # 5) 端口是否被别的程序占着（本包进程会在启动时清掉，这里只报事实）
    for port in (443, 4000, 4106):
        try:
            import socket
            sock = socket.socket()
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(('127.0.0.1', port))
            sock.close()
        except OSError as exc:
            problems.append('端口 %d 被占用（%s）—— 上一轮没退干净，或别的程序占着'
                            % (port, exc.strerror or exc))

    report = ['WOR 环境自检 %s' % text, '=' * 60, *lines, '']
    if problems:
        report.append('发现问题 %d 项：' % len(problems))
        report += ['  - ' + item for item in problems]
    else:
        report.append('未发现问题。')
    body = '\n'.join(report)
    try:
        DOCS.mkdir(parents=True, exist_ok=True)
        (DOCS / 'envcheck.txt').write_text(body, encoding='utf-8')
    except OSError:
        pass
    return body, problems


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    body, problems = check()
    print(body, flush=True)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
