# -*- coding: utf-8 -*-
"""回归：CTD（协作房间）安全桩必须在补丁里，且必须最先执行。

【客户 bug】卡在「正在为您构建泰亚魔幻大陆 64%」，进程其实已经崩了。
客户 dump 里挖出的 Lua traceback（这行是唯一直接证据）：
    UI/Common/UIStatic.lua:380   in function 'ShowUI'
    common/Managers.lua:779      in function 'mtCTDData'
    common/RequireEx.lua:44      in function 'require'
    [C]                          in upvalue 'oldRequire'
    GameData/CTDData.lua:38      in method 'ctor'
    GameData/CTDData.lua:331     in method 'SetMatchState'   <-- 0xC0000005 崩在这
⇒ UIStatic.ShowUI 每次开界面都会 mtCTDData():TryToBlockFormSquads()，
  第一次就把 CTDData 构造起来，ctor 里 SetMatchState 打到 nil，进程直接死。
⇒ 离线私服没有 CTD/协作玩法（服务端全库 0 个 CTD op），所以打一个安全桩：
  功能全关 + 方法齐全返回 nil，并且要赶在任何一次 ShowUI 之前执行。

用法：python _tools/selfcheck/verify_ctd_guard.py
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TOOLS = os.path.join(ROOT, "_tools")
sys.path.insert(0, TOOLS)

fails = []


def check(name, cond, detail=""):
    print("   [%s] %-46s %s" % ("OK" if cond else "!!", name, detail))
    if not cond:
        fails.append(name)


PAIRS = {"(": ")", "[": "]", "{": "}"}


def lua_balance(text):
    """粗检 Lua 块结构：跳过字符串/注释，数 do..end、function..end、if..end 等。"""
    i, n = 0, len(text)
    depth = 0
    brackets = []
    tokens = []
    while i < n:
        c = text[i]
        if c == "-" and text.startswith("--", i):
            if text.startswith("--[[", i):
                j = text.find("]]", i)
                i = n if j < 0 else j + 2
            else:
                j = text.find("\n", i)
                i = n if j < 0 else j + 1
            continue
        if c in "\"'":
            q = c
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == q:
                    i += 1
                    break
                i += 1
            continue
        if c.isalpha() or c == "_":
            j = i
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            tokens.append(text[i:j])
            i = j
            continue
        if c in "([{":
            brackets.append(c)
        elif c in ")]}":
            if not brackets:
                return "多余的 %s" % c, tokens
            open_c = brackets.pop()
            if PAIRS.get(open_c) != c:
                return "括号不配对 %s%s" % (open_c, c), tokens
        i += 1
    if brackets:
        return "括号未闭合 %r" % (brackets,), tokens
    # for/while 自带 do，只数 do 不数 for/while；if 没有 do，单独数
    for t in tokens:
        if t in ("function", "if", "do", "repeat"):
            depth += 1
        elif t in ("end", "until"):
            depth -= 1
    if depth != 0:
        return "do/function/if 与 end 不配平（差 %d）" % depth, tokens
    return "", tokens


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    path = os.path.join(TOOLS, "ctd_safe_patch.lua")
    print("① 桩文件本身")
    check("ctd_safe_patch.lua 存在", os.path.isfile(path))
    if not os.path.isfile(path):
        print("FAILED")
        return 1
    with io.open(path, encoding="utf-8") as fh:
        src = fh.read()
    # 顶层块结构：整份文件必须是 balance 的
    body = src[src.index("do"):]        # 去掉头部注释
    err, _ = lua_balance(body)
    check("Lua 块结构配平", err == "", err)
    check("覆盖全局 mtCTDData", "_G.mtCTDData = getStub" in src)
    check("有防重入标记", "__WOR_CTD_SAFE" in src)
    for m in ("TryToBlockFormSquads", "IsCTDFuncOpen", "IsCTDShopOpen",
              "IsCTDCalendarOpen", "IsCTDActivityHallOpen", "SetMatchState",
              "SendMessageCTDGetInit", "GetCurrentRoomInfo"):
        check("定义了 %s" % m, ("stub.%s" % m) in src)
    check("TryToBlockFormSquads 返回 false",
          "stub.TryToBlockFormSquads    = function() return false end" in src)
    check("__index 兜底返回函数（不返回 nil）",
          "__index = function() return function() return nil end end" in src)
    # 2026-12-08 第二次复发：崩溃链改走 functions.lua:334 → require("GameData/CTDData")
    # → ctor:38 → SetMatchState:331，绕过 mtCTDData 全局桩。桩必须把
    # package.loaded 里的 CTDData 类也换成安全类，否则新路径照崩。
    check("替换 package.loaded CTDData（绕过 mtCTDData 的新崩溃链）",
          "package.loaded" in src and "GameData/CTDData" in src and "safeClass" in src)

    print()
    print("② 必须真的拼进补丁，且在第一个分块里（ShowUI 随时可能先跑）")
    import stage366
    full = stage366.patch_with_shop_state()
    check("整份补丁含桩", "__WOR_CTD_SAFE" in full, "%d 字节" % len(full))
    check("补丁仍以 PATCH_OK 收尾", full.rstrip().endswith("return 'PATCH_OK'"))
    import patch_chunker
    chunks = patch_chunker.split(full, 24000)
    check("第一个分块含桩", "__WOR_CTD_SAFE" in chunks[0],
          "共 %d 块" % len(chunks))
    head = full[:full.index("__WOR_CTD_SAFE")]
    check("桩在补丁很靠前的位置", len(head) < 24000, "前面只有 %d 字节" % len(head))

    print()
    if fails:
        print("FAILED（%d 项）" % len(fails))
        for f in fails:
            print("   -", f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
