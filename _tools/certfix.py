# -*- coding: utf-8 -*-
"""证书信任闸门 —— 把 gsdk 自签证书装进「受信任的根证书颁发机构」。

【为什么必须有这一步】
  开发机上当年手工导过一次证书，所以这台机器跑得好好的；
  但打包发给别人时，包里**没有任何一步**会导它。
  后果不是「报个证书错误」那么友好 —— 客户端 TLS 握手失败会卡在登录前，
  表现和「地区不提供服务」一模一样（见 procedures/工具-发给别人后一闪退出没权限.md）。

  gsdk_srv.py 自己只把证书放到 Cert:\\CurrentUser\\My（供 http.server 取用），
  那**不是**信任链的一环。客户端校验需要 LocalMachine\\Root。

【关键坑：指纹 ≠ 文件哈希】
  `certutil -hashfile gsdk.crt SHA1` 给的是**整个 DER 文件的** SHA1
  （本包是 409B3C02…），而证书在存储里的 Thumbprint 是**证书主体**的 SHA1
  （本包是 1CEBDCE1…）。拿文件哈希去 Root 里查永远查不到，
  于是会误判成「没导入」并反复重导 —— 这个假阴性必须先避开。
  这里直接按 DER 结构定位 tbsCertificate 再算 SHA1，不依赖 cryptography
  （虽然包里带了它，但开机第一步不该被一个可选依赖卡住）。

【判据】
  不是「导入命令没报错」，而是：按主体指纹在 LocalMachine\\Root 里能查到。
"""
import hashlib
import os
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")

CERT_NAME = "gsdk.crt"


def _cert_dir():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "_docs", "certs")


def cert_path():
    return os.path.join(_cert_dir(), CERT_NAME)


# --------------------------------------------------------------- DER 解析
def _der_len(buf, i):
    """读 DER 长度字段 → (长度, 内容起始索引)。"""
    if i >= len(buf):
        raise ValueError("DER 越界")
    b = buf[i]
    i += 1
    if b < 0x80:
        return b, i
    n = b & 0x7F
    if n == 0 or n > 4:
        raise ValueError("不支持的 DER 长度形式")
    v = 0
    for _ in range(n):
        if i >= len(buf):
            raise ValueError("DER 越界")
        v = (v << 8) | buf[i]
        i += 1
    return v, i


def _skip_tlv(buf, i):
    """跳过一整个 TLV，返回下一个 TLV 的起始索引。"""
    if i >= len(buf):
        raise ValueError("DER 越界")
    i += 1                      # tag
    ln, j = _der_len(buf, i)
    return j + ln


def _der_bytes(crt):
    """读证书文件 → DER 字节。支持 PEM（本包是 PEM）与裸 DER 两种。

    坑：gsdk.crt 是 **PEM**（以 `-----BEGIN CERTIFICATE-----` 开头），
    直接按 DER 解析会读到 0x2D（'-'）而不是 0x30（SEQUENCE），
    算出个垃圾指纹，然后「导入成功但复查永远不生效」——这个假阴性绕了好几圈。
    """
    with open(crt, "rb") as f:
        buf = f.read()
    if b"-----BEGIN CERTIFICATE-----" in buf:
        import base64
        lines = [ln.strip() for ln in buf.splitlines()]
        keep = []
        inside = False
        for ln in lines:
            if ln.startswith(b"-----BEGIN CERTIFICATE-----"):
                inside = True
                continue
            if ln.startswith(b"-----END CERTIFICATE-----"):
                break
            if inside and ln and not ln.startswith(b"-----"):
                keep.append(ln)
        return base64.b64decode(b"".join(keep))
    return buf


def cert_thumbprint(crt=None):
    """取证书指纹（= Windows 里显示的 Thumbprint，SHA1、大写十六进制）。

    【实测结论，别再改回去】
      最初按 RFC5280 用 SHA1(tbsCertificate 的完整 TLV) 算，得到 F5B3CC30…，
      而 Windows 对该文件的 `X509Certificate2.Thumbprint` 报的是 1CEBDCE1…，
      SHA1(整个 DER) 恰好等于 1CEBDCE1…。
      所以对这个证书（以及 .NET 读 PEM 时的口径）**直接用整份 DER 的 SHA1**。
      证据：_certdbg2.py —— WHOLE match=True，TLV/CONTENT 都 False。

    注意 `certutil -hashfile gsdk.crt SHA1` 给的是 409B3C02…，那是**整文件**
    （含 PEM 头尾 base64 文本）的哈希，不是证书的，别拿来当指纹用。
    """
    crt = crt or cert_path()
    buf = _der_bytes(crt)
    if not buf:
        return None
    return hashlib.sha1(buf).hexdigest().upper()


# --------------------------------------------------------------- 存储查询
def is_trusted(crt=None):
    """→ (bool, 指纹或 None)。按指纹查机器和当前用户 Root。"""
    crt = crt or cert_path()
    if not os.path.exists(crt):
        return False, None
    try:
        tp = cert_thumbprint(crt)
    except Exception:  # noqa: BLE001
        tp = None
    if not tp:
        return False, None
    # Windows exposes the effective ROOT stores directly through Python's SSL
    # API.  This covers both machine and current-user trust without spawning a
    # second PowerShell process (which can hang during game startup).
    try:
        import ssl
        for der, _encoding, _trust in ssl.enum_certificates("ROOT"):
            if hashlib.sha1(der).hexdigest().upper() == tp:
                return True, tp
    except Exception:  # noqa: BLE001
        pass
    ps = (
        "$tp='%s'; "
        "if ((Test-Path ('Cert:\\LocalMachine\\Root\\'+$tp)) -or "
        "(Test-Path ('Cert:\\CurrentUser\\Root\\'+$tp))) "
        "{ 'FOUND' } else { 'MISSING' }"
    ) % tp
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, text=True, errors="replace", timeout=60)
        return ("FOUND" in (r.stdout or "")), tp
    except Exception:  # noqa: BLE001
        return False, tp


def ensure(verbose=True):
    """确保证书在受信任根。修不好抛 RuntimeError（fail-fast，别假装起来了）。

    返回指纹字符串。
    """
    crt = cert_path()
    if not os.path.exists(crt):
        raise RuntimeError("证书文件缺失：%s" % crt)

    ok, tp = is_trusted(crt)
    if ok:
        if verbose:
            print("    [cert] 证书已在受信任根 (%s)" % (tp or "?"))
        return tp

    if verbose:
        print("    [cert] 证书不在受信任根 (%s)，正在导入 ..." % (tp or "?"))

    out = ""
    try:
        import ctypes
        is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        is_admin = False
    store_args = [] if is_admin else ["-user"]
    store_path = "LocalMachine" if is_admin else "CurrentUser"
    # 普通权限只写 CurrentUser，不再为本地游戏强制弹 UAC。
    try:
        r = subprocess.run(["certutil", *store_args, "-addstore", "-f", "Root", crt],
                           capture_output=True, text=True, errors="replace", timeout=120)
        out = (r.stdout or "") + (r.stderr or "")
    except FileNotFoundError:
        ps = ("Import-Certificate -FilePath '%s' "
              "-CertStoreLocation Cert:\\%s\\Root | Out-Null") % (crt, store_path)
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True, errors="replace", timeout=120)
        out = (r.stdout or "") + (r.stderr or "")

    # 判据：按指纹复查，不信「命令没报错」
    ok2, tp2 = is_trusted(crt)
    if not ok2:
        hint = ""
        low = out.lower()
        if "access is denied" in low or "拒绝访问" in out:
            hint = "（没有管理员权限，请以管理员身份运行）"
        raise RuntimeError("证书导入后复查仍未生效（指纹 %s）%s" % (tp2 or "?", hint))
    if verbose:
        print("    [cert] 已导入受信任根 (%s)" % (tp2 or "?"))
    return tp2


if __name__ == "__main__":
    try:
        tp = ensure()
        print("OK  thumbprint=%s" % tp)
        sys.exit(0)
    except Exception as e:  # noqa: BLE001
        print("FAIL %r" % (e,))
        sys.exit(3)
