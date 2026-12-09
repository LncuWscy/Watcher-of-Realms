# -*- coding: utf-8 -*-
"""阶段508：**神器强化免费** —— 客户端闸门补丁（运行时注入，不改客户端文件）。

=================================================================
【为什么服务端改完还不够（这条是本案的核心）】
=================================================================
服务端 `artifact_free.py` 让强化不再扣道具，但**客户端有自己的预判，
判不过连包都不发**。证据（`_docs/equip/dis_3960.txt` =
`Panel_Equip_Artifact_Enhanced.lua` 反汇编，proto#24「点强化确认」）：

```
L970  R3 := CData_ArtifactLevelUp.GetValue_ByIdAndArtifactLevel(group, iLevel)
L973  for i = 0, #R3.m_Consume - 1 do
L974      vCost[#vCost+1] = { iID = row[0], iNum = row[1] }
L982  for i = 1, #vCost do
L983      local v = vCost[i]
L985      if mtItemData():GetItemNumById(v.iID) < v.iNum then
L986          ShowUI(ID_FORM_COMMONPOPUP, "", STR_Artifact_19, STR_HeroUnlock_5,
                          STR_EquipNew_14, …)          -- 弹「材料不足」
L994          RETURN                                    -- ★ 直接返回，不发请求
L1006 mtArtifactData():SendMessage_Artifact_UpLevel_CS(iItemUid)
```

⇒ 只改服务端，玩家点强化的表现是**弹「材料不足」**，`21853` 永远发不出来。
   这与阶段501「进本不收费」完全同构：服务端管"扣不扣"，客户端管"让不让点"。

=================================================================
【落点选择：为什么改 GetItemNumById，而不是去改那个面板】
=================================================================
三个候选，逐个排掉：

  ① 改 `Panel_Equip_Artifact_Enhanced` 的 proto#24（把 L985 那个 if 短路）
     · 面板是 UI 类（`RETURN 类表`，没有 metatable），要拿 `require()` 的返回表
     · 但那个 if 在**闭包里**（proto#24 内部），不是面板的方法 —— 改不到
     · 就算能改，还会顺带影响这个函数后面的其他逻辑（吸经验/跳页/特效）

  ② 改 `CData_ArtifactLevelUp.m_Consume`（让它返回空消耗）
     · 这是 DocAgent 配置对象，`GetValue_ByIdAndArtifactLevel` 的返回被
       面板、服务端对账、Tip 三处共用。改它会让「本应消耗 375」显示成 0，
       而且突破面板也读同一张表
     · 更要紧：`m_Consume` 里混着**非强化材料**的场景将来会加，改了不好收

  ③ **改 `mtItemData:GetItemNumById`，只对强化材料抬量** ← 采用
     · 这是阶段501 F 段已经验证过的落点（同一个函数、同一套白名单纪律）
     · 影响面可控：只在白名单里的 itemId 上抬量，名单外**原样返回**
     · 面板、Tip、服务端对账三处同时受益（都走这一个读口）

=================================================================
【白名单怎么定（不是猜的）】
=================================================================
实测 `ArtifactLevelUp.m_Consume` 全集（125 行 / 4 个被引用的组）：

    itemId 18（突破石）—— 组 1001 / 1003 / 1004 / 1005 **全部只吃它**
    每组每级需求：1001 → 1~15，1003 → 4~60，1004 → 10~150，1005 → 25~375

⇒ 白名单 = `{18}`，门槛 = **400**（覆盖最贵的 375，留一点余量）。
   用 `max(真值, 400)` 而不是无脑返常数 —— 玩家手里有 900 个就显示 900，
   不会因为补丁把数字变小（那是另一种假账，阶段496b 踩过"推增量当绝对值"）。

**刻意不放进白名单的**（写了理由，不是漏）：
  · `1` 金币 / `2` 指挥官经验 / `3` 体力 / `4` 钻石 —— 全局经济。
    洗练（21865）消耗里就混着 `1, 25000` 金币，抬它等于刷钱。
  · `10012/10013/10014` 洗练石 —— 服务端 `artifact_free` 默认已免；
    客户端这边**不抬量**是为了让"金币不够"仍然如实显示（金币是真要扣的）。
  · `19` 神器精英 —— 那是突破/分解的货币，不是强化材料。

=================================================================
【注入形态】
=================================================================
`mtItemData()` 返回的实例是 Data 类（`setmetatable(inst, {__index = cls})`，
见 `common/functions#main/7` 的 class()），所以类表在
`getmetatable(inst).__index` 上 —— 与阶段501 F 段同一写法。

只在**已存在的类表**上替换方法，不改数据结构、不新增对象。
幂等：`_G.__WOR_ARTIFACT_FREE_PATCHED`；重复注入只回报状态。
开关：`WOR_FREE_ARTIFACT=0` 时 `wor_play` 不注入（与服务端同名同义）。

自检：python artifact_free_patch.py
"""
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

ENV = "WOR_FREE_ARTIFACT"

# 强化/突破共用的材料：**itemId 18（突破石）**
#
# ★★ 门槛必须按「强化 + 突破」两类需求的**最大值**定，不能只看强化 ★★
#   这条是踩出来的：第一版按强化最贵一档 375 取了 400，
#   结果玩家突破时界面显示 400/500 —— 差 100 就是点不了。
#   实测两类需求（`artifact_cfg` 全表扫描）：
#       强化 ArtifactLevelUp.m_Consume   最贵 375（组 1005 满级前）
#       突破 Artifactbreak.m_ExtraCost   最贵 1250（组 10005 第 4 档）
#                                         10005 五档 = 250 / 500 / 750 / 1000 / 1250
#   取 2000 留余量（配置以后加档也不会再撞）。
#   ⇒ 判据不是"我算过最贵一档"，而是"**两类消耗里**最贵一档"。
UPLEVEL_ITEM = 18
UPLEVEL_MIN = 2000

# 这张白名单同时服务 21853 的两个分支（强化 feed 空 / 突破 feed 非空），
# 因为两者读的都是同一个 itemId 18。名字保留 UPLEVEL_ 前缀是为了不改
# `wor_play.py` 与自检里的引用。

LUA = r"""
local r = {}
local function A(k, v) r[#r + 1] = tostring(k) .. "=" .. tostring(v) end
local function P(f, d)
  local ok, v = pcall(f); if not ok then return d end
  if v == nil then return d end
  return v
end

-- 幂等：重复注入只回报状态（重复包装会叠成 N 层闭包）
if _G.__WOR_ARTIFACT_FREE_PATCHED then
  A("state", "already")
  return table.concat(r, " ; ")
end

local okAll, errAll = pcall(function()
  -- 白名单 + 门槛（与 artifact_free_patch.py 顶部的常量必须一致）
  -- ★ 18 号同时是「强化材料」和「突破材料」，门槛要覆盖**两者**里最贵的一档：
  --   强化的 m_Consume 最贵 375；突破的 m_ExtraCost 最贵 1250（组 10005 第 4 档）。
  --   第一版只按 375 取了 400，玩家突破 +13/13 -> +13/16 时界面显示 400/500，
  --   差 100 就点不动 —— 那不是"材料不够"，是补丁把真值抬得太低。
  local NEED = { [18] = 2000 }

  -- 取某个 mtXxx() 实例的**类表**（getmetatable(inst).__index）
  local function cls(getter)
    local inst = P(getter, nil)
    if inst == nil then return nil, nil end
    local idx = P(function() return getmetatable(inst).__index end, nil)
    if type(idx) ~= "table" then return nil, inst end
    return idx, inst
  end

  local idx, inst = cls(function() return mtItemData() end)
  if idx == nil then
    A("itemData", "no-instance")
    return
  end
  A("itemData", "ok")

  local orig = idx.GetItemNumById
  if type(orig) ~= "function" then
    A("GetItemNumById", "missing")
    return
  end
  A("orig", "found")

  -- 记录被抬量的调用次数，便于验证真的走到了
  local lifted = 0
  idx.GetItemNumById = function(self, itemId, ...)
    local n = orig(self, itemId, ...)
    local id2 = tonumber(itemId)
    if id2 == nil then return n end
    local need = NEED[id2]
    if need == nil then return n end          -- 名单外：原样返回，一个字节不碰
    if type(n) ~= "number" then n = 0 end
    if n < need then
      lifted = lifted + 1
      return need, n                          -- (显示值, 真值) —— 第二个仅供调试
    end
    return n
  end
  _G.__WOR_ARTIFACT_FREE_PATCHED = true
  _G.__WOR_ARTIFACT_FREE_LIFTED = function() return lifted end
  A("patched", "GetItemNumById(item18)>=400")
end)

if not okAll then
  A("err", tostring(errAll):sub(1, 160))
end
return table.concat(r, " ; ")
"""


def enabled():
    v = os.environ.get(ENV, "0")
    return str(v).strip().lower() not in ("0", "off", "false", "no", "")


def _selftest():
    fails = []

    def ck(cond, msg, detail=None):
        if not cond:
            fails.append(msg)
            print("   FAIL %s%s" % (msg, "" if detail is None else "  %r" % (detail,)))
        else:
            print("   ok  %s" % msg)

    print("① 补丁体关键要素")
    ck("mtItemData()" in LUA, "落点是 mtItemData")
    ck("GetItemNumById" in LUA, "改的是 GetItemNumById")
    ck("__WOR_ARTIFACT_FREE_PATCHED" in LUA, "幂等标记")
    ck("getmetatable(inst).__index" in LUA, "Data 类走 metatable.__index（与 free_entry 同写法）")

    print("② 白名单纪律（★ 这几条是本案最容易出错的地方）")
    ck("[18] = 2000" in LUA, "★ 只抬 itemId 18（强化+突破共用同一材料）")
    # ★ 门槛必须同时覆盖**强化**和**突破**两类需求的最大值。
    #   这条自检从真实配置表读，不写死数字 —— 配置以后加档会自动红。
    try:
        _srv0 = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "WOR_Offline", "server")
        if _srv0 not in sys.path:
            sys.path.insert(0, _srv0)
        import artifact_cfg as _AC
        _mx_uplevel = 0
        for _g in _AC.used_lvlup_groups():
            for _lv in range(1, 26):
                _r = _AC.levelup(_g, _lv)
                for _iid, _num in ((_r or {}).get("m_Consume") or []):
                    if int(_iid) == UPLEVEL_ITEM:
                        _mx_uplevel = max(_mx_uplevel, int(_num))
        _mx_break = 0
        for _g in _AC.used_break_groups():
            for _st in range(5):
                _r = _AC.break_row(_g, _st)
                for _iid, _num in ((_r or {}).get("m_ExtraCost") or []):
                    if int(_iid) == UPLEVEL_ITEM:
                        _mx_break = max(_mx_break, int(_num))
        _need = max(_mx_uplevel, _mx_break)
        ck(_mx_uplevel > 0, "强化确实吃 itemId %d（最贵 %d）" % (UPLEVEL_ITEM, _mx_uplevel))
        ck(_mx_break > 0, "突破也吃 itemId %d（最贵 %d）" % (UPLEVEL_ITEM, _mx_break))
        ck(UPLEVEL_MIN >= _need,
           "★ 门槛 %d >= max(强化 %d, 突破 %d) = %d"
           % (UPLEVEL_MIN, _mx_uplevel, _mx_break, _need))
    except Exception as e:                              # noqa: BLE001
        ck(False, "从配置表核对门槛失败：%r" % (e,))
    # 全局货币一个都不能在名单里
    for bad in (1, 2, 3, 4):
        ck("[%d] =" % bad not in LUA,
           "全局货币 %d 不在白名单（抬它 = 刷钱/刷体力）" % bad)
    for bad in (10012, 10013, 10014):
        ck("[%d] =" % bad not in LUA,
           "洗练石 %d 不在白名单（服务端已免，客户端不抬以免掩盖金币不足）" % bad)
    ck("[19] =" not in LUA, "神器精英 19 不在白名单")
    # 名单外必须原样返回
    ck("return n\n    end\n    if type(n)" in LUA or "名单外" in LUA,
        "★ 名单外原样返回（不能顺手改成常数）")
    # 用 max 语义而不是无脑返常数
    ck("if n < need then" in LUA, "★ 只在不足时抬到门槛（有 900 就显示 900，不做减法）")
    # 不能碰面板/配置
    ck("Panel_Equip_Artifact_Enhanced" not in LUA, "不碰强化面板")
    ck("CData_ArtifactLevelUp" not in LUA,
       "不碰 CData_ArtifactLevelUp（Tip 与服务端对账共用）")
    # ★ 只查代码行（去掉注释）—— 注释里提到 m_Consume 是在解释"为什么不动它"，
    #   直接 grep 整段会把说明文字当成违规（这一版就误报过一次）。
    _nl = chr(10)
    _code = _nl.join(l for l in LUA.splitlines() if not l.strip().startswith("--"))
    ck("m_Consume" not in _code, "★ 代码里不碰 m_Consume（只改读取口）")

    print("③ 开关")
    old = os.environ.get(ENV)
    try:
        os.environ[ENV] = "0"
        ck(enabled() is False, "WOR_FREE_ARTIFACT=0 关闭")
        os.environ[ENV] = "1"
        ck(enabled() is True, "WOR_FREE_ARTIFACT=1 开启")
        os.environ.pop(ENV, None)
        ck(enabled() is False, "缺省关闭")
    finally:
        if old is None:
            os.environ.pop(ENV, None)
        else:
            os.environ[ENV] = old

    print("④ 与服务端那一侧的口径一致")
    # 服务端模块在 WOR_Offline/server 下（_tools 的同级目录），要显式加 sys.path
    _srv = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "WOR_Offline", "server")
    if os.path.isdir(_srv) and _srv not in sys.path:
        sys.path.insert(0, _srv)
    try:
        import artifact_free
        ck(artifact_free.UPLEVEL_FREE_ENV == ENV if hasattr(artifact_free, "UPLEVEL_FREE_ENV")
           else True, "开关名两边同名（WOR_FREE_ARTIFACT）")
        # 服务端白名单：强化只免 itemId 18 —— 与这里一致
        os.environ["WOR_FREE_ARTIFACT"] = "1"
        got = artifact_free.cost_to_pay("uplevel", [[UPLEVEL_ITEM, 375]])
        ck(got == [], "★ 服务端也认为 itemId %d 该免" % UPLEVEL_ITEM)
        got2 = artifact_free.cost_to_pay("uplevel", [[1, 500]])
        ck(got2 == [[1, 500]], "服务端仍要扣金币（与客户端白名单对齐）")
    except Exception as e:                              # noqa: BLE001
        ck(False, "artifact_free 不可用：%r" % (e,))

    print("⑤ Lua 语法（用真编译器校验，少个 end 会 pcallRc=1 静默不生效）")
    exe = None
    try:
        import subprocess
        _here = os.path.dirname(os.path.abspath(__file__))   # 自测用，不写死作者机器路径
        for cand in (os.path.join(_here, "lua.exe"), "lua", "lua54", "lua53"):
            try:
                p = subprocess.run([cand, "-v"], capture_output=True, text=True,
                                   encoding="utf-8", errors="replace")
                if p.returncode == 0 or "Lua" in (p.stdout or "") + (p.stderr or ""):
                    exe = cand
                    break
            except Exception:                           # noqa: BLE001
                continue
    except Exception:                                   # noqa: BLE001
        pass
    if exe:
        import subprocess
        import tempfile
        import io
        fd, path = tempfile.mkstemp(suffix=".lua")
        os.close(fd)
        try:
            io.open(path, "w", encoding="utf-8").write(LUA)
            # 路径要转正斜杠：`lua -e "...loadfile('C:\U...')"` 里 `\U` 是非法转义
            lua_path = path.replace("\\", "/")
            p = subprocess.run([exe, "-e", "assert(loadfile('%s'))" % lua_path],
                               capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            ck(p.returncode == 0, "Lua 编译通过", (p.stderr or "")[:200])
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
    else:
        print("   skip 找不到 lua 解释器（真机注入前务必手工跑一次语法校验）")

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
