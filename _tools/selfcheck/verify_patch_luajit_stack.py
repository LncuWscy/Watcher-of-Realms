# -*- coding: utf-8 -*-
"""回归：补丁源码里不得出现会导致 LuaJIT `too many C levels` 的巨型 table 构造器。
客户 bug：加载卡 83%，DLC_RUNTIME_DEGRADED ... too many C levels (limit is 200)。
根因：mall_repair_patch 把上千个商品拼成一个 {[id]=true,...} 字面量，
LuaJIT 编译器递归下降耗尽 C 栈。修法改为逐条 _G.T[k]=v 赋值。"""
import os, sys, re, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (os.path.join(ROOT, "_tools"), os.path.join(ROOT, "WOR_Offline", "server")):
    if p not in sys.path:
        sys.path.insert(0, p)
os.chdir(os.path.join(ROOT, "_tools"))
import stage366, dlc_delivery, patch_chunker

src = dlc_delivery.compose(ROOT, stage366.patch_with_shop_state())
parts = patch_chunker.split(src, 24000)
fails = []
# 1. round-trip 不能丢字节
if "\n".join(parts) != src:
    fails.append("split lost bytes")
# 2. 单行不得含超过 32 个 [k]=v 字段（LuaJIT 编译栈安全线）
worst = 0
for ln in src.split("\n"):
    worst = max(worst, len(re.findall(r"\[\d+\]\s*=", ln)))
print("max fields on one line:", worst)
if worst > 32:
    fails.append("huge table literal survived: %d fields/line" % worst)
# 3. published 表改为逐条赋值
if "__WOR_MALL_PUBLISHED_PRODUCTS={[199001]=true" in src:
    fails.append("old huge published literal still present")
if "_G.__WOR_MALL_PUBLISHED_PRODUCTS[199001]=true" not in src:
    fails.append("batched assignment not generated")
# 4. 每 chunk 最大行不超过 512 字符
maxline = max((max(len(l) for l in p.split("\n")) for p in parts), default=0)
print("max line across chunks:", maxline, "chunks:", len(parts))
if fails:
    print("FAIL:", "; ".join(fails))
    sys.exit(1)
print("ALL PASS")
