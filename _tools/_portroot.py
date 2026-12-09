# -*- coding: utf-8 -*-
"""包根定位 —— 让启动链不再依赖写死的 D:\\Yx\\WOR。

历史原因（见 procedures/工具-搬家后服务端秒退卡握手.md）：
工程长在 D:\\Yx\\WOR，源码里一百多处写死这个前缀。搬到别人机器/别的盘
就全线静默崩（wor_play.py 只把子进程输出重定向进 play.log，自己继续等满
120 秒，前台看起来只是「卡住」）。

这里的做法：只在**启动链真正会执行的那几处**改成按 __file__ 推包根。
不批量替换源码 —— 中文字面量容易被改坏，而且大量写死路径只出现在注释里。

包根 = _tools 的父目录。
"""
import os

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
DOCS = os.path.join(ROOT, "_docs")


def p(*parts):
    """包根下的路径拼接。"""
    return os.path.join(ROOT, *parts)


# 常用固定位置
EXE = p("Watcher of Realms.exe")
DATA = p("Watcher of Realms_Data")
CERTS = os.path.join(DOCS, "certs")
SHOTS = os.path.join(DOCS, "shots")
MUF = os.path.join(DOCS, "muf")
MUF_EXPORT = os.path.join(DOCS, "muf_export")
SERVER = p("WOR_Offline", "server")
GM = p("_gm")
PORTABLE = p("_portable")


def ensure_dirs():
    """首次运行时把运行期要写的目录建好。

    发给别人时包里带的是空 _docs（或干脆没这个目录）；
    服务端起来第一件事就是往 _docs 写日志，目录不在就 FileNotFoundError。
    """
    for d in (DOCS, CERTS, SHOTS, os.path.join(DOCS, "gameplain"),
              os.path.join(DOCS, "gameenc"), os.path.join(DOCS, "re")):
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
