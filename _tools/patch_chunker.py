# -*- coding: utf-8 -*-
"""把 418KB 的 Lua 补丁切成多个自包含的 load() 单元。

切点只在「顶层块边界」：col-0 的 end 行、或顶层 do...end 内部的顶层语句边界。
每段都是完整语句，可独立 load+pcall，段间只通过 _G 共享（补丁本身就是这么写的）。
"""
import re


def _split_top_ends(text):
    """按 col-0 的 end 行切。"""
    lines = text.split("\n")
    segs, start = [], 0
    for i, l in enumerate(lines):
        if l.rstrip() == "end":
            segs.append("\n".join(lines[start:i + 1]))
            start = i + 1
    segs.append("\n".join(lines[start:]))
    return [s for s in segs if s.strip()]


def _merge(segs, target):
    """把小段合并到 target 字节左右。"""
    groups, cur = [], ""
    for s in segs:
        if cur and len(cur) + len(s) + 1 > target:
            groups.append(cur)
            cur = s
        else:
            cur = (cur + "\n" + s) if cur else s
    if cur.strip():
        groups.append(cur)
    return groups


def _split_big_do(chunk, limit):
    """顶层 do...end 太大时，在体内顶层语句边界拆成多个 do...end。
    体内若有缩进 2 格的 local，说明变量跨语句共享，则不拆。"""
    if len(chunk) <= limit:
        return [chunk]
    lines = chunk.split("\n")
    lead = 0
    while lead < len(lines) and not lines[lead].strip():
        lead += 1
    tail = len(lines)
    while tail > lead and not lines[tail - 1].strip():
        tail -= 1
    core = lines[lead:tail]
    # 允许 do 前面带注释
    head = 0
    while head < len(core) and core[head].lstrip().startswith("--"):
        head += 1
    if head >= len(core) or core[head].strip() != "do" or core[-1].rstrip() != "end":
        return [chunk]
    body = core[head + 1:-1]
    # 体内若有缩进 2 格的 local，变量跨语句共享，不拆
    if any(re.match(r"^  local[ \t]", l) for l in body):
        return [chunk]
    cuts = set()
    for i in range(1, len(body)):
        if not body[i - 1].strip() and re.match(r"^  [^ \t]", body[i]):
            cuts.add(i)
    if not cuts:
        return [chunk]
    groups, cur, size = [], [], 0
    for i, line in enumerate(body):
        cur.append(line)
        size += len(line) + 1
        if i in cuts and size > limit * 0.6:
            groups.append(cur)
            cur, size = [], 0
    if cur:
        groups.append(cur)
    out = ["do\n" + "\n".join(g) + "\nend" for g in groups if g]
    prefix = "\n".join(lines[:lead + head])
    suffix = "\n".join(lines[tail:])
    if prefix.strip():
        out[0] = prefix + "\n" + out[0]
    if suffix.strip():
        out[-1] = out[-1] + "\n" + suffix
    return out


def split(text, target_bytes=24000):
    """返回 list[str]；join 回去与原文逐字节相同。"""
    groups = _merge(_split_top_ends(text), target_bytes)
    out = []
    for g in groups:
        out.extend(_split_big_do(g, target_bytes))
    assert "\n".join(out) == text, "split lost bytes"
    return out


if __name__ == "__main__":
    import os, sys, io
    import os as _os
    W = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    for p in (os.path.join(W, "_tools"), os.path.join(W, "WOR_Offline", "server"),
              os.path.join(W, "_portable")):
        if p not in sys.path:
            sys.path.insert(0, p)
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    os.chdir(os.path.join(W, "_tools"))
    import stage366, dlc_delivery
    src = dlc_delivery.compose(W, stage366.patch_with_shop_state())
    parts = split(src, 24000)
    print("total %d -> %d chunks" % (len(src), len(parts)))
    for i, g in enumerate(parts):
        print("  #%02d %6d B %4d lines | %s" % (i, len(g), g.count("\n"),
              g.strip().split("\n")[0][:56]))
    joined = "\n".join(parts)
    print("round-trip identical:", joined == src)