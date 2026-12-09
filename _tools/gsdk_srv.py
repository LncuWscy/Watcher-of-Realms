# -*- coding: utf-8 -*-
"""阶段177：接管 gsdk 配置请求 —— 解除「构建泰亚魔幻大陆 58%」。

【根因（DownloadCache/../ERROR.log 实测）】
  E.. windows_platform.cpp:153] DownloadSetting, request failed, can_retry = 3,
      err = 5, msg = net::ERR_CONNECTION_CLOSED,
      url = https://gsdk-va.bytegsdk.com/service/settings/v3/?caller_name=cpp_downloader_config
            &device_platform=windows&package_name=&channel=win_usa&version_code=
            &app_id=watcherofrealms&os_api=0&hades_version=1.16.0.9&device_id=16319843
  重试 3 次（21s/31s/41s）后放弃 → 加载条停在 58% → 弹「发生错误」。

  这是 GSdk 的**下载器配置**请求，纯 HTTP(S)，与游戏 SDP 协议无关。
  hosts 里没有 gsdk 域名，请求走系统代理（is_proxy=1, 127.0.0.1:7897），
  代理拒绝/关闭 → ERR_CONNECTION_CLOSED。

【修法】
  1) hosts 已加 127.0.0.1 gsdk-va.bytegsdk.com / gsdk.bytegsdk.com
  2) 本脚本在 443 起一个 TLS 服务，用自签名证书回应
     /service/settings/v3/ 请求，返回最小合法 JSON（带 ret=0）
  3) 证书由脚本自签（玩家姿态：自签即可，客户端不校验证书链时可直接通过；
     若客户端校验，再走下一步 patch 关闭校验）

用法：
  python gsdk_srv.py           # 443
  python gsdk_srv.py 8443      # 自定义端口
"""
import datetime
import http.server
import json
import os
import socket
import ssl
import subprocess
import sys
import threading

sys.stdout.reconfigure(encoding="utf-8")

CERT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_docs", "certs")
CERT = os.path.join(CERT_DIR, "gsdk.crt")
KEY = os.path.join(CERT_DIR, "gsdk.key")


def make_cert():
    """自签证书（openssl 优先，缺失则用 PowerShell 生成）。"""
    os.makedirs(CERT_DIR, exist_ok=True)
    if os.path.exists(CERT) and os.path.exists(KEY):
        return True

    # 1) 试 openssl
    for exe in ("openssl", "openssl.exe"):
        try:
            r = subprocess.run(
                [exe, "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                 "-keyout", KEY, "-out", CERT, "-days", "3650",
                 "-subj", "/CN=gsdk-va.bytegsdk.com",
                 "-addext", "subjectAltName=DNS:gsdk-va.bytegsdk.com,"
                 "DNS:gsdk.bytegsdk.com,DNS:*.bytegsdk.com"],
                capture_output=True, encoding="utf-8", errors="replace")
            if r.returncode == 0 and os.path.exists(CERT):
                print("[cert] openssl 生成成功")
                return True
        except Exception:
            pass

    # 2) PowerShell / .NET 兜底
    try:
        ps = (
            "$d='%s'; New-Item -ItemType Directory -Force -Path $d | Out-Null;"
            "$c=New-SelfSignedCertificate -DnsName 'gsdk-va.bytegsdk.com',"
            "'gsdk.bytegsdk.com','*.bytegsdk.com' "
            "-CertStoreLocation 'Cert:\\CurrentUser\\My' "
            "-NotAfter (Get-Date).AddYears(10);"
            "$p=$c.PSPath;"
            "Export-PfxCertificate -Cert $p -FilePath \"$d\\gsdk.pfx\" "
            "-Password (ConvertTo-SecureString -String 'wor' -Force -AsPlainText) | Out-Null;"
            "Write-Output 'PFX_OK'"
        ) % CERT_DIR.replace("'", "''")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                           capture_output=True, encoding="utf-8", errors="replace")
        pfx = os.path.join(CERT_DIR, "gsdk.pfx")
        if os.path.exists(pfx):
            print("[cert] PowerShell 已生成 PFX")
            return True
        print("[cert] PowerShell 失败:", (r.stderr or r.stdout or "")[:200])
    except Exception as e:
        print("[cert] 异常:", e)

    return os.path.exists(CERT)


# [阶段180] 全量合法 settings 键值（键名来自 tgrpdownloader.dll 字符串表实证）。
# 缺键有被判"invalid setting_string"的风险，因此给全套默认值。
_FULL = {
    "use_sync_executor": 0,
    "max_download_thread_count": 4,
    "max_chunk_download_thread_count": 4,
    "total_buffer_size": 8388608,
    "per_buffer_size": 65536,
    "lock_java_buffer": 0,
    "monitor_connect_and_io": 0,
    "download_event_limit_count": 0,
    "download_event_limit_mb": 0,
    "download_event_limit_sec": 0,
    "multi_task_max_parallel_count": 3,
    "multi_progress_interval_ms": 500,
    "throttle_factor": 1,
    "sleep_time_threshold": 100,
    "throttle_factor_min": 1,
    "throttle_factor_max": 8,
    "throttle_factor_step": 1,
    "other_speed_delta_threshold": 0,
    "log_level": 2,
    "print_log": 1,
    "setting_tag": "zgame",
    "retry_count": 3,
    "backup_retry_count": 2,
    "connect_time_out": 8000,
    "read_time_out": 20000,
    "time_out_increment": 0,
    "ios_enable_background": 1,
    "net_lib": 0,
    "data_compliance": 0,
    "download_speed_report_interval": 0,
    "chunk_download": 1,
    "chunk_thread": 4,
    "chunk_min_init_mb": 4,
    "chunk_min_kb": 256,
    "chunk_max_kb": 4096,
    "multi_host": 0,
    "flush_ms_fg": 500,
    "flush_ms_bg": 2000,
    "auto_resume": 1,
    "multi_task_sort": 0,
    "net_change_retry": 3,
    "ios_bg_mode": 0,
    "ios_bg_task_num": 1,
    "right_move_proportion_max": 0,
    "left_move_proportion_min": 0,
    "thread_priority": 0,
    "thread_core": 0,
    "global_throttle_net_speed": 0,
    "global_throttle_smoothness": 0,
    "global_throttle_only_foreground": 0,
    "space_limit_mb": 0,
}

import os as _os

# [阶段183] 真实结构：{"data": {"settings": {<扁平键值>}}}
# 依据：tgrpdownloader.dll 里 "data" 与 "settings" 两字面量相邻，
# 紧接 "SettingRequester, get async setting success" / "parse settings ex = %s"。
_KV_MIN = {"ios_enable_background": 1, "setting_tag": "zgame"}

_MODE = _os.environ.get("WOR_GSDK_MODE", "C")

if _MODE == "A":
    SETTINGS_BODY = {"data": {"settings": dict(_FULL)}}
elif _MODE == "B":
    SETTINGS_BODY = {"data": {"settings": dict(_KV_MIN)}}
elif _MODE == "C":
    SETTINGS_BODY = {"data": dict(_FULL)}
elif _MODE == "D":
    SETTINGS_BODY = {"data": {"settings": dict(_FULL)}, "ret": 0, "errmsg": ""}
else:
    SETTINGS_BODY = {"data": {"settings": dict(_FULL)}}


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _reply(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        # [阶段180] 不主动 close：经代理时 close 语义容易让对端先断，导致读 body 失败
        self.send_header("Connection", "keep-alive")
        self.send_header("Keep-Alive", "timeout=30")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def do_GET(self):
        p = self.path.split("?")[0]
        print("[gsdk] GET %s" % self.path[:180])
        if "/service/settings/" in p:
            self._reply(SETTINGS_BODY)
        elif p in ("/", "/health"):
            self._reply({"ret": 0})
        else:
            self._reply({"ret": 0, "errmsg": "", "data": {}})

    def do_POST(self):
        n = 0
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        body = b""
        if n:
            try:
                body = self.rfile.read(n)
            except Exception:
                pass
        print("[gsdk] POST %s (%dB)" % (self.path[:160], len(body)))
        self._reply(SETTINGS_BODY)

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()


def serve(port, use_tls):
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    if use_tls:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(CERT, KEY)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        print("[gsdk] HTTPS 已启动 :%d" % port)
    else:
        print("[gsdk] HTTP  已启动 :%d" % port)
    srv.serve_forever()


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 443
    if not make_cert():
        print("[gsdk] 证书生成失败，退化为 HTTP 模式（客户端仍会因 TLS 握手失败断开）")

    tls_ok = os.path.exists(CERT) and os.path.exists(KEY)
    raw_mode = os.environ.get("WOR_GSDK_RAW", "1") == "1"
    try:
        if raw_mode:
            serve_raw(port, tls_ok)
        else:
            serve(port, tls_ok)
    except OSError as e:
        print("[gsdk] 绑定 :%d 失败: %s" % (port, e))
        print("[gsdk] 若是权限问题，改用 8443 并配合端口转发/ring3 代理")
        return 2
    return 0


# ================= [阶段181] 裸 socket HTTP 应答器 =================
# 目的：完全控制响应字节，排除 http.server 的 Server 头与分段问题。
import socket as _sock
import threading as _th


def _read_http_head(conn, limit=1 << 20):
    buf = bytearray()
    while b"\r\n\r\n" not in buf:
        d = conn.recv(65536)
        if not d:
            return None
        buf += d
        if len(buf) > limit:
            return None
    return bytes(buf)


def _raw_client(conn, addr):
    import time as _t
    _t0 = _t.time()
    try:
        conn.settimeout(30)
        head = _read_http_head(conn)
        _t1 = _t.time()
        if not head:
            return
        # [阶段186] 打印完整请求头，逐行，便于看 Accept-Encoding / HTTP 版本
        try:
            txt = head.decode("latin-1", "replace")
            print("[gsdk-raw] ===== 请求头 ===== 对端 %s" % (addr[0],), flush=True)
            for ln in txt.split("\r\n"):
                if ln.strip():
                    print("[gsdk-raw]   | %s" % ln[:220], flush=True)
        except Exception:
            pass
        try:
            first = head.split(b"\r\n", 1)[0].decode("latin-1", "replace")
        except Exception:
            first = "?"
        print("[gsdk-raw] %s  %s" % (addr[0], first[:160]), flush=True)

        # 读掉可能存在的 body
        clen = 0
        for line in head.split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                try:
                    clen = int(line.split(b":", 1)[1].strip())
                except Exception:
                    clen = 0
                break
        if clen:
            try:
                conn.recv(min(clen, 1 << 20))
            except Exception:
                pass

        body = json.dumps(SETTINGS_BODY, ensure_ascii=False).encode("utf-8")
        resp = (
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: " + str(len(body)).encode() + b"\r\n"
            b"Connection: close\r\n"
            b"\r\n" + body
        )
        conn.sendall(resp)
        import time as _t
        _dt = (_t.time() - _t0) * 1000
        print("[gsdk-raw] 耗时 %.0fms（读头 %.0fms / 应答 %.0fms）"
              % (_dt, (_t1 - _t0) * 1000, (_dt - (_t1 - _t0) * 1000)), flush=True)
        # [阶段187] 立刻发 FIN 告知数据结束（不能死等对端关，Cronet 在 keep-alive 下不主动关）
        try:
            conn.shutdown(_sock.SHUT_WR)
        except Exception:
            pass
        print("[gsdk-raw] -> 200 %dB（已发 FIN）" % len(body), flush=True)
        # 短暂 drain（非阻塞节奏），避免 RST 打断对端未读完的数据
        try:
            conn.settimeout(0.3)
            for _ in range(4):
                d2 = conn.recv(4096)
                if not d2:
                    break
        except Exception:
            pass
    except Exception as e:
        print("[gsdk-raw] 异常: %s" % e, flush=True)
    finally:
        try:
            conn.close()
        except Exception:
            pass


def serve_raw(port, use_tls):
    srv = _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM)
    srv.setsockopt(_sock.SOL_SOCKET, _sock.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(64)
    if use_tls:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(CERT, KEY)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        print("[gsdk-raw] HTTPS 裸 socket 已启动 :%d" % port, flush=True)
    else:
        ctx = None
        print("[gsdk-raw] HTTP 裸 socket 已启动 :%d" % port, flush=True)

    while True:
        try:
            c, a = srv.accept()
        except Exception:
            continue
        if ctx is not None:
            try:
                c = ctx.wrap_socket(c, server_side=True)
            except Exception as e:
                print("[gsdk-raw] TLS 失败: %s" % e, flush=True)
                try:
                    c.close()
                except Exception:
                    pass
                continue
        _th.Thread(target=_raw_client, args=(c, a), daemon=True).start()


if __name__ == "__main__":
    sys.exit(main())



