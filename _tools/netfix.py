# -*- coding: utf-8 -*-
"""网络重定向自检 / 自修复 —— 「服务器启动了，客户端却连官方」的根因闸门。

【这次为什么写它】
2026-10-20 20:28 用户实测：启动器一切正常（4000/4015/4106/9110/4700 全部 LISTEN），
客户端却弹「非常抱歉，Watcher of Realms 暂时没有在您所在的国或地区提供服务」。
两条证据把根因钉死：

    Flog:  LoginTcpSocket Connect to LoginServer IP: 54.176.187.52 Port: 4000
    dualsrv_spawn.log:  [4106] <= op=  ... 一条都没有

⇒ 客户端根本没连本机。`hosts` 里 21 条 WOR 域名**全被注释**（文件 mtime 17:07:51），
   `login.ztdheros.com` 走公网解析 → 官方 IP → 官方回「地区不支持」。
   服务端没问题，是「路被断了」。旧脚本只在 `observe_run.py` 这类实验脚本里
   顺手 `reg add` 复位注册表，`hosts` 从来没人管 —— 所以断一次就再也起不来。

【本模块做三件事】
  1. hosts：每个必需域名必须有**非注释、且映射到 127.0.0.1** 的行（缺则补，错则改，
     注释则取消注释）。只动 WOR 自己那几行，别家的条目一律不碰。
  2. 注册表：`Last_Login_Success_IP/Port` 必须指 127.0.0.1:4000。
     客户端断线重连会优先用这个「上次成功 IP」，指错了就绕过 hosts。
  3. 实证：DNS 解析 + TCP 连本机端口，两者都得通才算「路是通的」。

用法：
    python netfix.py            # 只体检（不改任何东西），退出码 0=通 / 1=不通
    python netfix.py --apply    # 体检 + 修复
    python netfix.py --json     # 机器可读

代码里：
    import netfix
    netfix.ensure()        # 修好并返回报告；修不了就抛 RuntimeError（fail-fast，别假装起来了）
    netfix.check()         # 只读体检
"""
import io
import json
import os
import socket
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

# ★ 2026-10-28：不再写死 C:\Windows，也不再假定 System32 就是 System32。
#   客户机器上出现过两种形态，看起来都是「改不了 hosts」：
#     · FileNotFoundError(2, 'No such file or directory') —— 路径根本不存在。
#       原因之一是 Windows 不在 C 盘（%SystemRoot% 才是权威），
#       原因之二是 32 位 Python 在 64 位系统上被重定向到 SysWOW64，
#       而 SysWOW64 下**没有** drivers\etc —— 这台机器实测就没有。
#     · PermissionError(13) —— 文件在，但被只读/安全软件锁住。
#   两条都在本文件里兜住：路径按 %SystemRoot% 算，写不进去依次降级。
def _hosts_path():
    root = os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"
    cand = os.path.join(root, "System32", "drivers", "etc", "hosts")
    # 被 WOW64 重定向时 System32 会解析到 SysWOW64；用 Sysnative 绕回去。
    alt = os.path.join(root, "Sysnative", "drivers", "etc", "hosts")
    if not os.path.isdir(os.path.dirname(cand)) and os.path.isdir(os.path.dirname(alt)):
        return alt
    return cand


HOSTS = _hosts_path()
REG_KEY = r"HKCU\Software\Watcher of Realms\Watcher of Realms"
# 写 hosts 失败时，降级链用到的临时文件名（与 hosts 同目录，保证同卷 rename）
HOSTS_TMP = HOSTS + ".netfix_tmp"
REG_IP = "Last_Login_Success_IP_h300546025"
REG_PORT = "Last_Login_Success_Port_h876276265"
LOCAL_IP = "127.0.0.1"

# 必需域名 → 期望端口（端口只用于体检连通性，不参与 hosts 改写）。
# 依据：阶段26 实测的完整回落链（Flog 抓到的 getaddrinfo 节点）+ gsdk 下载器。
REQUIRED = {
    "login.ztdheros.com": 4000,
    "report.ztdheros.com": 4015,
    "report.zgame-ap.moontontech.com": 4015,
    "wor-us.games.skystone.games": 4106,
    "wor-us-sandbox.games.skystone.games": 4106,
    "compliance-vn.games.skystone.games": 443,
    "compliance-vn-backup.games.skystone.games": 443,
    "compliance-vn-sandbox.games.skystone.games": 443,
    "track-us.mproject.skystone.games": 9110,
    "track.mproject.skystone.games": 9110,
    "mproject.skystone.games": 9110,
    "gsdk-va.bytegsdk.com": 443,
    "gsdk.bytegsdk.com": 443,
}


# ------------------------------------------------------------------ hosts
def _read_hosts():
    """读 hosts 原字节 → (文本, 是否带 BOM, 换行符)。

    按字节读、按 utf-8-sig 解：这台机器上的 hosts 是 UTF-8 带 BOM 的，
    用 GBK 解会把中文注释读成乱码再写回去 —— procedures 里已经记过这个坑。
    """
    try:
        with open(HOSTS, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        # 文件不在（被安全软件藏起来 / 被删 / 路径算错）不是死局：
        # 按空文件处理，修的时候把它建出来（见 fix_hosts）。
        return "", False, True
    bom = raw.startswith(b"\xef\xbb\xbf")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # 有些 ghost 系统 / 旧工具的 hosts 是 GBK，硬用 utf-8 解会直接抛。
        text = raw.decode("gbk", "replace")
    crlf = "\r\n" in text
    return text, bom, crlf


def _parse_line(line):
    """→ (ip, domain) 或 None。注释行 / 空行返回 None。"""
    s = line.split("#", 1)[0].strip()
    if not s:
        return None
    parts = s.split()
    if len(parts) < 2:
        return None
    return parts[0], parts[1].lower()


def hosts_state(text):
    """→ {domain: ip 或 None(未映射)}，只看**有效**（非注释）行。"""
    out = {}
    for line in text.splitlines():
        got = _parse_line(line)
        if not got:
            continue
        ip, dom = got
        out[dom] = ip
    return out


def _rewrite_hosts(text):
    """把每个必需域名改成 `127.0.0.1 <domain>`；缺的追加到 WOR 区块尾部。

    只碰 REQUIRED 里的域名。返回 (新文本, 改动列表)。
    """
    want = set(REQUIRED)
    lines = text.splitlines()
    changes = []
    seen = set()
    out = []

    for line in lines:
        got = _parse_line(line)
        if not got:
            # 注释行里如果藏着必需域名 → 取消注释（这是本次事故的形态）
            stripped = line.lstrip()
            if stripped.startswith("#"):
                body = stripped.lstrip("#").strip()
                parts = body.split()
                if len(parts) >= 2 and parts[1].lower() in want and parts[1].lower() not in seen:
                    dom = parts[1].lower()
                    if parts[0] == LOCAL_IP:
                        out.append("%s %s" % (LOCAL_IP, parts[1]))
                        seen.add(dom)
                        changes.append("uncomment %s" % dom)
                        continue
            out.append(line)
            continue

        ip, dom = got
        if dom not in want:
            out.append(line)
            continue
        if dom in seen:
            out.append(line)     # 重复条目不动（别把用户的文件拆散）
            continue
        seen.add(dom)
        if ip == LOCAL_IP:
            out.append(line)
        else:
            out.append("%s %s" % (LOCAL_IP, got[1]))
            changes.append("repoint %s %s->%s" % (dom, ip, LOCAL_IP))

    missing = [d for d in REQUIRED if d not in seen]
    if missing:
        if out and out[-1].strip():
            out.append("")
        out.append("# WOR 本地私服 —— 由 netfix.py 自动补齐 %s" % time.strftime("%Y-%m-%d %H:%M"))
        for dom in missing:
            out.append("%s %s" % (LOCAL_IP, dom))
            changes.append("append %s" % dom)

    return "\n".join(out) + "\n", changes


def _clear_attrs():
    """清 hosts 的只读/系统/隐藏属性。

    os.chmod 只能清只读位；**System / Hidden 属性它清不掉**，而 ghost 系统与
    部分安全软件正是靠这两个属性把 hosts 变成「看得见改不了」。
    """
    try:
        subprocess.run(["attrib", "-R", "-S", "-H", HOSTS],
                       capture_output=True, timeout=20)
    except Exception:  # noqa: BLE001
        pass


def _write_direct(data):
    with open(HOSTS, "wb") as f:
        f.write(data)


def _write_replace(data):
    """写到同目录临时文件再原子替换 —— 有些锁只锁原文件句柄，不锁目录。"""
    with open(HOSTS_TMP, "wb") as f:
        f.write(data)
    os.replace(HOSTS_TMP, HOSTS)


def fix_hosts():
    """→ (changes, backup_path)。已经全对时 changes == []，**不写文件**（保留 mtime）。

    写不进去时按「最可能修好」的顺序降级，而不是直接把 PermissionError 甩给用户：
      1. 直接写
      2. 清属性（只读/系统/隐藏）后再写
      3. 同目录临时文件 + 原子替换
      4. 目录本身不在（SysWOW64 重定向 / 被挪走）→ 建目录再写
    每一步都**读回校验**：安全软件会「写入返回成功但内容没变」，
    不读回来就等于把假成功当成了修好。
    """
    missing_file = not os.path.isfile(HOSTS)
    text, bom, crlf = _read_hosts()
    new, changes = _rewrite_hosts(text)
    if not changes:
        return [], None

    backup = None
    if not missing_file:
        backup = "%s.bak_netfix_%s" % (HOSTS, time.strftime("%Y%m%d_%H%M%S"))
        with open(HOSTS, "rb") as src, open(backup, "wb") as dst:
            dst.write(src.read())
        if crlf:
            new = new.replace("\n", "\r\n")
        data = new.encode("utf-8")
        if bom:
            data = b"\xef\xbb\xbf" + data
    else:
        # 文件原本不存在：按 CRLF + 无 BOM 新建（记事本与解析器都认）。
        data = new.replace("\n", "\r\n").encode("utf-8")

    steps = (
        ("直接写入", lambda: _write_direct(data)),
        ("清属性后写入", lambda: (_clear_attrs(), _write_direct(data))[1]),
        ("临时文件替换", lambda: (_clear_attrs(), _write_replace(data))[1]),
        ("建目录后写入", lambda: (os.makedirs(os.path.dirname(HOSTS), exist_ok=True),
                                _write_direct(data))[1]),
    )
    errs = []
    for desc, fn in steps:
        try:
            fn()
        except OSError as e:
            errs.append("%s：%r" % (desc, e))
            continue
        try:
            back = io.open(HOSTS, encoding="utf-8-sig", errors="replace").read()
        except OSError as e:
            errs.append("%s：写后读不回 %r" % (desc, e))
            continue
        if all(("%s %s" % (LOCAL_IP, d)) in back for d in REQUIRED):
            if desc != "直接写入":
                changes.append("hosts 通过「%s」写入（目标 %s）" % (desc, HOSTS))
            break
        errs.append("%s：读回内容不含全部 13 条（多半被安全软件拦了）" % desc)
    else:
        raise PermissionError(
            "hosts 写入失败（目标 %s）。可能原因：安全软件 hosts 保护 / 只读属性 / "
            "组策略锁定。明细：%s" % (HOSTS, "；".join(errs)))

    _flush_dns()
    return changes, backup


def is_admin():
    """当前进程是否管理员。写 hosts / 导证书都要它，失败时用它区分原因。"""
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


# ── 自动提权 ────────────────────────────────────────────────────────────
# 提权失败时 ShellExecuteW 的返回值（<=32 都是错误码，不是进程句柄）
_SE_ERR = {
    0: "系统内存不足",
    2: "找不到文件",
    3: "找不到路径",
    5: "拒绝访问（UAC 被点了「否」，或被组策略挡住）",
    31: "无法打开指定程序",
}

# 子进程标记：提到权限后带着它进来，避免无限弹 UAC
ELEVATED_FLAG = "--elevated-child"


class _Elevated(Exception):
    """「已经交给提权进程了」的信号 —— 不是错误，调用方应安静退出。"""


def is_elevated_child(argv=None):
    """本次是不是「提权后的子进程」。是的话摘掉标记，返回 True。"""
    argv = sys.argv if argv is None else argv
    if ELEVATED_FLAG in argv:
        argv.remove(ELEVATED_FLAG)
        os.environ["WOR_ELEVATED"] = "1"
        return True
    return os.environ.get("WOR_ELEVATED") == "1"


def elevate(argv=None):
    """以管理员身份重新拉起「自己 + 同样的参数」，弹 UAC。

    → True  已交给提权进程（**调用方必须立刻退出**，否则会跑两份）
    → False 没提成（点了「否」/ 策略禁止 / 本来就已经是管理员）

    【为什么必须有它】
      2026-10-23 对方机器：手上那个 `WORServer.exe` 是 asInvoker 版，
      双击不弹 UAC → 普通权限跑 → netfix 写 hosts 得到 PermissionError(13)
      → 服务端几秒就退，用户只看到 exit=0。
      只写清单不够（旧包 / 被杀软改过 / 从别处拷来的 exe 清单会失效），
      所以让脚本**自己发现权限不够就地重开**，不依赖用户记得右键。

    【防死循环】提到权限后命令行带 ELEVATED_FLAG，子进程见到它就不再提。
    """
    if is_admin():
        return False
    if os.environ.get("WOR_ELEVATED") == "1":
        return False                    # 已经提过一次还没成 → 别再弹

    argv = list(sys.argv if argv is None else argv)
    if ELEVATED_FLAG in argv:
        return False                    # 自己就是子进程

    exe = sys.executable
    params = subprocess.list2cmdline([ELEVATED_FLAG] + argv[1:])
    try:
        import ctypes
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    except Exception as e:  # noqa: BLE001
        print("    !! 请求管理员权限时出错：%r" % (e,))
        return False

    if rc > 32:
        return True
    print("    !! 请求管理员权限失败：%s"
          % _SE_ERR.get(int(rc), "错误码 %s" % rc))
    return False


def _flush_dns():
    try:
        subprocess.run(["ipconfig", "/flushdns"], capture_output=True, timeout=20)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ registry
def reg_state():
    """→ {"ip": str|None, "port": int|None}"""
    ip = port = None
    try:
        r = subprocess.run(["reg", "query", REG_KEY, "/v", REG_IP],
                           capture_output=True, encoding="utf-8", errors="replace")
        for line in (r.stdout or "").splitlines():
            if REG_IP in line:
                # 值是 REG_BINARY，形如 3132372E302E302E3100（"127.0.0.1\0"）
                hexs = line.split()[-1]
                try:
                    ip = bytes.fromhex(hexs).rstrip(b"\x00").decode("utf-8", "replace")
                except ValueError:
                    ip = None
    except Exception:  # noqa: BLE001
        pass
    try:
        r = subprocess.run(["reg", "query", REG_KEY, "/v", REG_PORT],
                           capture_output=True, encoding="utf-8", errors="replace")
        for line in (r.stdout or "").splitlines():
            if REG_PORT in line:
                try:
                    port = int(line.split()[-1], 0)
                except ValueError:
                    port = None
    except Exception:  # noqa: BLE001
        pass
    return {"ip": ip, "port": port}


def fix_reg():
    """→ changes 列表。已经对就不写。"""
    st = reg_state()
    changes = []
    if st["ip"] != LOCAL_IP:
        hexs = LOCAL_IP.encode("utf-8").hex().upper() + "00"
        subprocess.run(["reg", "add", REG_KEY, "/v", REG_IP, "/t", "REG_BINARY",
                        "/d", hexs, "/f"], capture_output=True)
        changes.append("reg %s %r->%s" % (REG_IP, st["ip"], LOCAL_IP))
    if st["port"] != 4000:
        subprocess.run(["reg", "add", REG_KEY, "/v", REG_PORT, "/t", "REG_DWORD",
                        "/d", "4000", "/f"], capture_output=True)
        changes.append("reg %s %r->4000" % (REG_PORT, st["port"]))
    return changes


# ------------------------------------------------------------------ 实证
def _resolve(domain):
    """→ IP 列表（走系统解析栈，与客户端同一条路：hosts 优先于 DNS）。"""
    try:
        return sorted({ai[4][0] for ai in socket.getaddrinfo(domain, None)})
    except socket.gaierror:
        return []


def _tcp(host, port, timeout=0.6):
    try:
        with socket.create_connection((host, port), timeout):
            return True
    except OSError:
        return False


def probe_ports():
    """哪些本地端口现在有人监听（服务端起没起）。"""
    out = {}
    for p in sorted({4000, 4015, 4106, 9110, 4700, 443}):
        s = socket.socket()
        s.settimeout(0.25)
        try:
            out[p] = s.connect_ex((LOCAL_IP, p)) == 0
        finally:
            s.close()
    return out


def check():
    """只读体检。→ 报告 dict，含 ok / hosts 明细 / 注册表 / 端口 / 磁盘。
    ok 只判「路通不通」（hosts + 注册表 + DNS 解析），端口是服务端起没起，另算。
    磁盘单独在 `disk_report()`，因为它不是「路」的问题，但会以另一种方式让启动失败。"""
    # hosts 读不到（路径不存在 / 被安全软件独占）也要给出可读报告，不能抛：
    # ensure() 是靠 check() 决定要不要修的，这里抛出去等于闸门自己先炸了。
    hosts_error = ""
    try:
        text, _bom, _crlf = _read_hosts()
    except (OSError, UnicodeDecodeError) as e:
        text = ""
        hosts_error = "读不到 hosts：%r" % (e,)
    st = hosts_state(text)

    hosts_issues = {}
    if hosts_error:
        hosts_issues["(hosts 文件)"] = hosts_error
    for dom in REQUIRED:
        ip = st.get(dom)
        if ip is None:
            hosts_issues[dom] = "未映射（行被注释或不存在）"
        elif ip != LOCAL_IP:
            hosts_issues[dom] = "指到 %s（应为 %s）" % (ip, LOCAL_IP)

    reg = reg_state()
    reg_issues = []
    if reg["ip"] != LOCAL_IP:
        reg_issues.append("%s = %r（应为 %s）" % (REG_IP, reg["ip"], LOCAL_IP))
    if reg["port"] != 4000:
        reg_issues.append("%s = %r（应为 4000）" % (REG_PORT, reg["port"]))

    # 最硬的判据：客户端要用的那个域名，系统解析出来是不是本机
    resolved = _resolve("login.ztdheros.com")
    dns_ok = LOCAL_IP in resolved

    return {
        "hosts_ok": not hosts_issues,
        "hosts_issues": hosts_issues,
        "reg_ok": not reg_issues,
        "reg_issues": reg_issues,
        "login_resolved": resolved,
        "dns_ok": dns_ok,
        "ports": probe_ports(),
        "disk": disk_report(),
        "ok": (not hosts_issues) and (not reg_issues) and dns_ok,
    }


# ------------------------------------------------------------------ 磁盘
def _free_gb(path):
    """→ (free_gb, total_gb)。用 shutil.disk_usage，跨盘通用。"""
    import shutil
    try:
        u = shutil.disk_usage(path)
        return u.free / float(1 << 30), u.total / float(1 << 30)
    except OSError:
        return None, None


def _dir_mb(path):
    import os as _os
    total = 0
    for root, _dirs, files in _os.walk(path):
        for f in files:
            try:
                total += _os.path.getsize(_os.path.join(root, f))
            except OSError:
                pass
    return total / float(1 << 20)


def disk_report():
    """→ {"ok": bool, "c_free_gb":…, "temp_mb":…, "frida_dirs":…, "why": str}

    【为什么这条必须查】
    2026-10-20 21:1x 真机上发生过：服务端一切正常、端口全 LISTEN，但 frida 注入报

        PermissionDeniedError('error writing to file: No space left on device')

    ⇒ 补丁（时间修复 + 引导禁用）根本没装上 ⇒ 主城黑屏、后面的验收全是假失败。
    根因是 `%TEMP%` 里堆了 **1052 个 frida-* 目录、46.8 GB**（每轮注入都会留一份
    agent 解包），而 TEMP 在 C 盘、C 盘已经 **0 GB 可用**。清掉 994 个旧目录后
    释放 43.37 GB，问题消失。

    判据：C 盘 < 2 GB 视为「会失败」；< 5 GB 给出告警但仍放行（能跑，只是脆）。
    """
    import glob as _glob
    temp = os.environ.get("TEMP") or os.environ.get("TMP") or "/tmp"
    free_gb, _total = _free_gb(temp)
    frida_dirs = _glob.glob(os.path.join(temp, "frida-*"))
    out = {
        "temp": temp,
        "c_free_gb": round(free_gb, 2) if free_gb is not None else None,
        "frida_dirs": len(frida_dirs),
        "temp_mb": None,
        "ok": True,
        "why": "",
    }
    # temp 很大时才算体积（避免每次都遍历几万个文件）
    if len(frida_dirs) > 200:
        out["temp_mb"] = round(_dir_mb(temp), 1)
    if free_gb is None:
        out["why"] = "取不到磁盘信息（不影响启动）"
        return out
    if free_gb < 2.0:
        out["ok"] = False
        out["why"] = ("C 盘只剩 %.2f GB：frida 注入会报 No space left on device，"
                      "补丁装不上 → 主城黑屏" % free_gb)
    elif free_gb < 5.0:
        out["why"] = "C 盘只剩 %.2f GB，能跑但很脆（跑一轮注入约需百 MB）" % free_gb
    return out


def clean_frida_temp(keep_hours=2):
    """删 `%TEMP%\\frida-*`（保留 keep_hours 内新建的）→ (删除数, 释放 MB)。

    frida 每次注入都会解包一份 agent 到 TEMP，正常退出不一定清掉；
    本项目每轮实机验收都会留一个 —— 这是这套工具链自己的垃圾，删了会被重新解包。
    """
    import glob as _glob
    import shutil
    import time as _time
    temp = os.environ.get("TEMP") or os.environ.get("TMP") or "/tmp"
    cutoff = _time.time() - keep_hours * 3600
    n = 0
    freed = 0.0
    for d in _glob.glob(os.path.join(temp, "frida-*")):
        try:
            if os.path.getmtime(d) > cutoff:
                continue
            freed += _dir_mb(d)
            shutil.rmtree(d, ignore_errors=False)
            n += 1
        except OSError:
            pass
    return n, round(freed, 1)


def fix(report=None):
    """修好 → (changes, report_after)。

    两件事**各自独立尝试**：hosts 写不进去不能顺带把注册表也跳过
    （2026-10-22 对方机器的形态就是 hosts 先抛 PermissionError，
    后面 reg 一行没跑，用户看到的却是「注册表正确」——其实是没验过）。
    写 hosts 的异常记进 changes 文本，由 ensure() 统一判死活。
    """
    rep = report or check()
    changes = []
    if not rep["hosts_ok"] or not rep["dns_ok"]:
        try:
            ch, bak = fix_hosts()
            if bak:
                changes.append("hosts 已备份到 %s" % bak)
            changes.extend(ch)
            if not ch:
                # hosts 文本看着对但解析不对 → 缓存问题，冲一下
                _flush_dns()
                changes.append("ipconfig /flushdns（hosts 文本已正确，清 DNS 缓存）")
        except (PermissionError, OSError) as e:
            changes.append("hosts 写入失败：%r" % (e,))
            if not is_admin():
                changes.append("原因：当前进程不是管理员（右键 → 以管理员身份运行）")
    if not rep["reg_ok"]:
        try:
            changes.extend(fix_reg())
        except Exception as e:  # noqa: BLE001
            changes.append("注册表写入失败：%r" % (e,))
    return changes, check()


def ensure(verbose=True):
    """启动闸门：不通就修；修完还不通就抛异常（别让服务端假装起来了）。

    **权限自愈**：发现不是管理员就在原地请求提权，成功后抛 `_Elevated`，
    由入口把「原进程退出、让提权后的那份接着干」这件事做掉。
    这样对方双击任何入口（哪怕那个 exe 的清单是 asInvoker）都不用记得右键。

    → 正常返回：报告 dict（此时路是通的）
    → 抛 _Elevated：已交给提权进程，调用方应 `sys.exit(0)` 结束自己
    → 抛 RuntimeError：真修不好（权限/安全软件/磁盘）

    另外顺手处理两件「会让启动静默失败」的事（都不是 hosts 的问题，但同一条命）：
      · 磁盘：C 盘 < 2 GB 直接中止；< 5 GB 告警
      · TEMP 里的 frida 残留：超过 200 个且 C 盘紧，就清理 2 小时前的
    """
    rep = check()

    disk = rep.get("disk") or {}
    if disk.get("frida_dirs", 0) > 200 and (disk.get("c_free_gb") or 99) < 10:
        n, freed = clean_frida_temp(keep_hours=2)
        if verbose and n:
            print("    [netfix] 清理 %d 个 frida 临时目录，释放 %.0f MB" % (n, freed))
        disk = rep["disk"] = disk_report()

    if disk and not disk.get("ok", True):
        raise RuntimeError("磁盘不够：%s\n    清法：python netfix.py --clean-temp"
                           % disk.get("why"))
    if verbose and disk.get("why"):
        print("    [netfix] 注意：%s" % disk["why"])

    if rep["ok"]:
        if verbose:
            print("    [netfix] 网络重定向 OK（13 个域名 -> 127.0.0.1，注册表 127.0.0.1:4000）")
        return rep

    if verbose:
        print("    [netfix] !! 客户端没有指向本机，正在修复 ...")
        for dom, why in sorted(rep["hosts_issues"].items()):
            print("             hosts %-38s %s" % (dom, why))
        for why in rep["reg_issues"]:
            print("             reg   %s" % why)
        if not rep["dns_ok"]:
            print("             DNS   login.ztdheros.com -> %s" % (rep["login_resolved"] or "解析失败"))

    # ★ 自动提权：还没动手改就先看有没有权限。
    #   普通权限下写 hosts 必 PermissionError，与其改了失败再报错，
    #   不如当场重开一个要管理员权限的自己（对方就不用记得右键了）。
    if not is_admin():
        if verbose:
            print("    [netfix] 当前不是管理员，正在请求提权（会弹 UAC，请点「是」）...")
        if elevate():
            raise _Elevated()

    changes, after = fix(rep)
    if verbose:
        for c in changes:
            print("             * %s" % c)
        print("    [netfix] 修复后：%s" % ("OK" if after["ok"] else "仍然不通"))

    if not after["ok"]:
        detail = "；".join(changes) if changes else "无改动"
        raise RuntimeError(
            "网络重定向修不好：hosts 需要管理员权限，或系统里另有工具在管理 hosts。"
            " 管理员=%s。目标=%s（系统盘=%s）。本轮动作：%s"
            " 手工处理：把 13 个 WOR 域名指向 127.0.0.1（当前备份 %s）"
            % (is_admin(), HOSTS, os.environ.get("SystemRoot") or "?",
               detail, os.path.dirname(HOSTS)))
    return after


# ------------------------------------------------------------------ CLI
def main(argv):
    as_json = "--json" in argv

    if "--clean-temp" in argv:
        n, freed = clean_frida_temp(keep_hours=2)
        print("清理 frida 临时目录：%d 个，释放 %.0f MB" % (n, freed))
        d = disk_report()
        print("C 盘可用：%s GB" % d["c_free_gb"])
        return 0

    if "--apply" in argv:
        rep = check()
        changes, after = fix(rep)
        if as_json:
            print(json.dumps({"before": rep, "changes": changes, "after": after},
                             ensure_ascii=False, indent=2))
        else:
            print("修复前 ok=%s" % rep["ok"])
            for c in changes:
                print("  * %s" % c)
            _pretty(after)
        return 0 if after["ok"] else 1

    rep = check()
    if as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        _pretty(rep)
    return 0 if rep["ok"] else 1


def _pretty(rep):
    print("hosts      : %s" % ("OK" if rep["hosts_ok"] else "不通"))
    for dom, why in sorted(rep["hosts_issues"].items()):
        print("             %-38s %s" % (dom, why))
    print("注册表     : %s" % ("OK" if rep["reg_ok"] else "不通"))
    for why in rep["reg_issues"]:
        print("             %s" % why)
    print("DNS 解析   : login.ztdheros.com -> %s %s"
          % (rep["login_resolved"] or "解析失败", "" if rep["dns_ok"] else "(不是本机!)"))
    print("本地端口   : %s" % "  ".join(
        "%d=%s" % (p, "up" if up else "down") for p, up in rep["ports"].items()))
    d = rep.get("disk") or {}
    if d:
        print("磁盘       : C 盘可用 %s GB   TEMP 里 frida-* %s 个   %s"
              % (d.get("c_free_gb"), d.get("frida_dirs"), d.get("why") or "OK"))
    print()
    print("结论       : %s" % ("路是通的" if rep["ok"] else "客户端会连官方，必须先修"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
