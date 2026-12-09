# -*- coding: utf-8 -*-
"""回归：CTDData.SetMatchState 字节码补丁必须在 logic.bin 里（第一个指令=RETURN）。

客户「卡64%」第3次复发的终极修复：直接改本体字节码，不依赖 Frida 注入时机。
SetMatchState:331 的 log.info(...) 会崩；补丁把该函数第一条指令改成 RETURN。

用法：python _tools/selfcheck/verify_ctd_bytecode_patch.py
"""
import re, sys, hashlib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
LP = ROOT / "Watcher of Realms_Data/StreamingAssets/lua/logic.bin"

def main():
    sys.stdout.reconfigure(encoding="utf-8")
    raw = LP.read_bytes()
    dec = bytes(b ^ 42 for b in raw)
    starts = [m.start() for m in re.finditer(rb"\x1bLua\x53", dec)] + [len(dec)]
    target = None
    for s, e in zip(starts, starts[1:]):
        name = re.search(rb"/([^/]+\.lua)", dec[s+30:s+500])
        if name and name[1] == b"CTDData.lua":
            target = s; break
    assert target is not None, "CTDData.lua chunk not found"
    # 原始 format1 chunk 里 SetMatchState proto 指令起点 = chunk+0x362c
    off = target + 0x362c
    instr = bytes(dec[off:off+4])
    ok = instr == bytes([0x26,0x00,0x80,0x00])  # RETURN A=0 B=R1
    print("   [%s] SetMatchState 第一条指令 = %s (期望 26008000=RETURN)" %
          ("OK" if ok else "!!", instr.hex()))
    if not ok:
        print("FAILED — logic.bin 没打 CTD 字节码补丁，客户仍会卡64%")
        return 1
    print("ALL PASS")
    return 0

if __name__ == "__main__":
    sys.exit(main())
