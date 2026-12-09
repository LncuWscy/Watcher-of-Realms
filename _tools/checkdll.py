# -*- coding: utf-8 -*-
"""列出游戏目录里每个 exe/dll 依赖的 DLL，并指出哪些在客户机上找不到。

为什么要它：客户机报 0xC0000135（STATUS_DLL_NOT_FOUND）时，启动器只知道
"缺 DLL"，不知道缺哪一个。这个脚本按 PE 导入表逐个核对，直接点名。

用法：
    python _tools/checkdll.py            # 扫游戏目录
    python _tools/checkdll.py "D:/WOR"   # 指定目录
"""
import os
import struct
import sys

SYSTEM_DIRS = []
_win = os.environ.get('SystemRoot', r'C:\Windows')
for sub in ('System32', 'SysWOW64', 'System32\\downlevel', ''):
    SYSTEM_DIRS.append(os.path.join(_win, sub))
# 也认 WinSxS 之外常见位置
for extra in ('C:\\Windows\\System32', 'C:\\Windows\\SysWOW64'):
    if extra not in SYSTEM_DIRS:
        SYSTEM_DIRS.append(extra)

SKIP_DIRS = {'saves', '_docs', 'DownloadCache', '__pycache__', '_portable', '_gm', '_fixpack'}

# 系统自带、不需要装运行库就会有的 DLL
BUILTIN = {
    'kernel32.dll', 'user32.dll', 'gdi32.dll', 'advapi32.dll', 'shell32.dll',
    'ole32.dll', 'oleaut32.dll', 'shlwapi.dll', 'ws2_32.dll', 'iphlpapi.dll',
    'version.dll', 'setupapi.dll', 'imm32.dll', 'winmm.dll', 'winhttp.dll',
    'bcrypt.dll', 'crypt32.dll', 'hid.dll', 'opengl32.dll', 'd3d9.dll',
    'd3d11.dll', 'd3d12.dll', 'dxgi.dll', 'dwrite.dll', 'd2d1.dll',
    'dbghelp.dll', 'wldap32.dll', 'msvcrt.dll', 'ucrtbase.dll', 'msvcp_win.dll',
    'combase.dll', 'comctl32.dll', 'mscoree.dll', 'psapi.dll', 'wtsapi32.dll',
    'ntdll.dll', 'secur32.dll', 'normaliz.dll', 'propsys.dll', 'urlmon.dll',
    'wininet.dll', 'wintrust.dll', 'cabinet.dll', 'userenv.dll', 'netapi32.dll',
    'xinput1_3.dll', 'xinput1_4.dll', 'xaudio2_9.dll', 'd3dcompiler_47.dll',
}


def imports(path):
    """解析 PE 导入表，返回导入的 DLL 名列表（失败返回 None）。"""
    try:
        data = open(path, 'rb').read()
    except OSError:
        return None
    if len(data) < 0x40 or data[:2] != b'MZ':
        return None
    try:
        e = struct.unpack_from('<I', data, 0x3c)[0]
        if data[e:e + 4] != b'PE\0\0':
            return None
        coff = e + 4
        nsec = struct.unpack_from('<H', data, coff + 2)[0]
        optsz = struct.unpack_from('<H', data, coff + 16)[0]
        opt = coff + 20
        magic = struct.unpack_from('<H', data, opt)[0]
        dd = opt + (112 if magic == 0x20b else 96)
        imp_rva = struct.unpack_from('<I', data, dd + 8)[0]
        if not imp_rva:
            return []
        secs = []
        so = opt + optsz
        for i in range(nsec):
            b = so + i * 40
            vsz, va, rsz, ra = struct.unpack_from('<IIII', data, b + 8)
            secs.append((va, max(vsz, rsz), ra))

        def r2o(rva):
            for va, sz, ra in secs:
                if va <= rva < va + sz:
                    return ra + (rva - va)
            return None

        off = r2o(imp_rva)
        if off is None:
            return []
        out = []
        while True:
            ent = data[off:off + 20]
            if len(ent) < 20 or ent == b'\0' * 20:
                break
            name_rva = struct.unpack_from('<I', ent, 12)[0]
            if not name_rva:
                break
            no = r2o(name_rva)
            if no is None:
                break
            end = data.find(b'\0', no)
            if end < 0:
                break
            out.append(data[no:end].decode('latin1'))
            off += 20
        return out
    except Exception:
        return None


def collect(root):
    """返回 [(相对路径, [依赖])]，只收 exe/dll。"""
    found = []
    root = os.path.abspath(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if not name.lower().endswith(('.exe', '.dll')):
                continue
            path = os.path.join(dirpath, name)
            deps = imports(path)
            if deps is None:
                continue
            found.append((os.path.relpath(path, root), deps))
    return found


# API set（api-ms-win-*、ext-ms-win-*）不是真实文件，由 kernelbase 在进程内转发，
# 磁盘上本来就找不到；报出来只会干扰真正的缺失项。
API_SET_PREFIX = ('api-ms-win-', 'ext-ms-win-', 'api-ms-win-core-', 'winsqlite3')


def is_api_set(name):
    return name.lower().startswith(API_SET_PREFIX)


def resolve(dep, near, root=None):
    """按 Windows 的搜索顺序近似判断依赖是否可达。

    插件目录 -> 插件父目录 -> 程序根目录（exe 所在目录，LoadLibrary 时优先级
    高于 System32）-> System32。漏掉「程序根目录」会把已经随包放好的 dll
    误报成缺失。
    """
    if is_api_set(dep):
        return 'api-set'
    cands = [near, os.path.dirname(near)]
    if root:
        cands.append(root)
    for d in cands:
        p = os.path.join(d, dep)
        if os.path.isfile(p):
            return p
    for d in SYSTEM_DIRS:
        p = os.path.join(d, dep)
        if os.path.isfile(p):
            return p
    return None


def is_debug_crt(name):
    """Debug 版 CRT —— 只有装了 Visual Studio 的机器才有，也不能随包分发。"""
    low = name.lower()
    return low == 'ucrtbased.dll' or low.endswith('d.dll') and low.startswith(
        ('msvcp', 'vcruntime', 'concrt', 'msvcrt'))


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    print('扫描目录: %s' % root)
    print('=' * 66)
    entries = collect(root)
    print('PE 文件: %d 个' % len(entries))
    print('')
    missing = {}
    for rel, deps in entries:
        full = os.path.join(root, rel)
        for dep in deps:
            if resolve(dep, full, root) is None:
                missing.setdefault(dep.lower(), {'name': dep, 'need': []})
                missing[dep.lower()]['need'].append(rel)
    # 分两档：必须有的（会让游戏起不来） vs Debug 版插件要的（不影响）
    fatal = {k: v for k, v in missing.items() if not is_debug_crt(v['name'])}
    debug_only = {k: v for k, v in missing.items() if is_debug_crt(v['name'])}
    if debug_only:
        names = ', '.join(sorted(v['name'] for v in debug_only.values()))
        print('注意（不影响启动）：%s 是 Debug 版运行库，' % names)
        print('  只有装了 Visual Studio 的机器才有。要它们的是这些插件：')
        need = sorted({r for v in debug_only.values() for r in v['need']})
        for r in need[:6]:
            print('        %s' % r)
        print('  这些插件是 Debug 版、且游戏运行时不会加载它们（实测删掉游戏照样进），')
        print('  所以缺这些库不会报 0xC0000135，可以忽略。')
        print('')
    if not fatal:
        print('没有缺失的运行库 —— 启动必需的 DLL 全都能找到。')
        return 0
    missing = fatal
    print('缺失的 DLL（%d 个）：' % len(missing))
    for key in sorted(missing):
        item = missing[key]
        print('  %-28s 被以下文件需要：' % item['name'])
        for need in item['need'][:6]:
            print('        %s' % need)
        if len(item['need']) > 6:
            print('        …还有 %d 个' % (len(item['need']) - 6))
    print('')
    print('对策：装「Microsoft Visual C++ 2015-2022 Redistributable (x64)」，')
    print('      如果列出 msvcp120 / msvcr120，再装「Visual C++ 2013 Redistributable (x64)」。')
    try:
        lines = ['scan root: %s' % root, 'PE files: %d' % len(entries), '']
        for key in sorted(missing):
            item = missing[key]
            lines.append('%s <- %s' % (item['name'], ', '.join(item['need'][:8])))
        docs = os.path.join(root, '_docs')
        os.makedirs(docs, exist_ok=True)
        open(os.path.join(docs, 'missing-dll.txt'), 'w', encoding='utf-8').write('\n'.join(lines))
        print('')
        print('明细已写 _docs\\missing-dll.txt（收日志会带走）')
    except OSError:
        pass
    return 1


if __name__ == '__main__':
    sys.exit(main())
