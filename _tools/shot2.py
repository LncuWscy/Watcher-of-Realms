# -*- coding: utf-8 -*-
"""阶段171：抓游戏窗口 —— 修 PrintWindow 失败问题。

stage170 已能定位窗口：
  hwnd=0x440D5E pid=4028 proc='Watcher of Realms' title='Watcher of Realms'
但 shot_window.py 返回失败。可能原因：
  ① bitblt/PrintWindow 在 Unity D3D 窗口上返回空（常见）
  ② PowerShell PNG 写入段编码或路径问题
  ③ 窗口最小化

本脚本走更可靠的路线：
  A) 先把窗口 Restore + 置前
  B) 用 ClientToScreen 取客户区矩形
  C) 从**屏幕**BitBlt 该矩形（不依赖 PrintWindow）
  D) 同时尝试 PrintWindow(2)，两条路各出一张图，哪张有效看哪张
"""
import base64
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

SW_RESTORE = 9
SRCCOPY = 0x00CC0020


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG),
                ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


def find_game_window():
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if "watcher" in buf.value.lower():
            found.append((hwnd, buf.value))
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else (None, None)


def grab(hwnd, use_printwindow, path):
    """抓一次。返回 (ok, msg)。"""
    if use_printwindow:
        rect = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        x, y = rect.left, rect.top
        w, h = rect.right - rect.left, rect.bottom - rect.top
        src_hdc = user32.GetWindowDC(hwnd)
    else:
        # 客户区 + 屏幕坐标
        cr = wt.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(cr))
        pt = wt.POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(pt))
        x, y = pt.x, pt.y
        w, h = cr.right - cr.left, cr.bottom - cr.top
        src_hdc = user32.GetDC(0)

    if w <= 0 or h <= 0:
        return False, "尺寸为 0 (%d x %d)" % (w, h)
    if not src_hdc:
        return False, "GetDC 失败"

    mdc = gdi32.CreateCompatibleDC(src_hdc)
    bmp = gdi32.CreateCompatibleBitmap(src_hdc, w, h)
    gdi32.SelectObject(mdc, bmp)

    if use_printwindow:
        ok = user32.PrintWindow(hwnd, mdc, 2)
        if not ok:
            ok = user32.PrintWindow(hwnd, mdc, 0)
        mode = "PrintWindow"
    else:
        ok = gdi32.BitBlt(mdc, 0, 0, w, h, src_hdc, x, y, SRCCOPY)
        mode = "BitBlt(screen)"

    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth = w
    bi.biHeight = -h
    bi.biPlanes = 1
    bi.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    got = gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)

    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    if use_printwindow:
        user32.ReleaseDC(hwnd, src_hdc)
    else:
        user32.ReleaseDC(0, src_hdc)

    if not got:
        return False, "%s: GetDIBits 失败" % mode

    # 判定是否全黑（Unity 常见：抓到黑图）
    raw = buf.raw
    nonblack = 0
    for i in range(0, min(len(raw), w * h * 4), 4 * 97):   # 抽样
        if raw[i] or raw[i + 1] or raw[i + 2]:
            nonblack += 1

    # [阶段376] 改用 PIL 直接写 PNG。
    # 原实现把 w*h*4 字节 base64 后塞进 PowerShell -Command，
    # 1080p 有 8MB -> 超过命令行 32767 字符上限 -> 必然失败（shot_window.py 同病）。
    try:
        from PIL import Image
        img = Image.frombuffer("RGBA", (w, h), raw, "raw", "BGRA", 0, 1)
        img.convert("RGB").save(path, "PNG")
    except Exception as e:
        return False, "%s: PNG 写入失败 %s" % (mode, e)
    return True, "%s %dx%d 非黑采样=%d" % (mode, w, h, nonblack)


def main():
    shot_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_docs", "shots")
    os.makedirs(shot_dir, exist_ok=True)

    hwnd, title = find_game_window()
    if not hwnd:
        print("未找到游戏窗口")
        return 2
    print("窗口 hwnd=0x%X title=%r" % (hwnd, title))

    # [阶段385] 强制置顶。
    # 原实现只 ShowWindow+SetForegroundWindow，被其它窗口挡住时 BitBlt 抓到的
    # 是别人的画面（实测抓到过 ComfyUI），会让人误判「画面有内容」。
    # SetWindowPos(HWND_TOPMOST) 才真正保证在最前。
    HWND_TOPMOST = -1
    SWP_NOMOVE = 0x0002
    SWP_NOSIZE = 0x0001
    SWP_SHOWWINDOW = 0x0040
    try:
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)
    except Exception as e:
        print("置顶失败: %s" % e)
    time.sleep(1.5)

    tag = sys.argv[1] if len(sys.argv) > 1 else "x"
    ok1, m1 = grab(hwnd, True, os.path.join(shot_dir, "w_pw_%s.png" % tag))
    print("  PrintWindow:", "OK " + m1 if ok1 else "FAIL " + m1)
    ok2, m2 = grab(hwnd, False, os.path.join(shot_dir, "w_scr_%s.png" % tag))
    print("  BitBlt    :", "OK " + m2 if ok2 else "FAIL " + m2)

    return 0 if (ok1 or ok2) else 3


if __name__ == "__main__":
    sys.exit(main())
