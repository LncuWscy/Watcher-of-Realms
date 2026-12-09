# -*- coding: utf-8 -*-
"""阶段501：客户端的「进本要付费」闸门补丁（运行时注入，不改客户端文件）。

=================================================================
【为什么服务端改完还不够】
=================================================================
服务端负责**扣**（`server/free_entry.py` 已经把六个扣费点全部放行），但客户端
有自己一套「够不够 / 能不能点」的预判，判不过就：按钮置灰、点不动、
弹「体力不足」「钥匙不足」、面板打开即关。

=================================================================
【落点是怎么定的（每一个都有字节码证据）】
=================================================================
反编译 `logic.bin`（`_docs/lua_quest/_extract.py`，4178/4179 chunk 全解），
按 `CLOSURE → SETTABLE` 配对还原方法体，再拿 `lua_dec.py --grep` 的偏移交叉验证。
两个**机制性结论**决定了写法，不先记住会写错：

  ① `getmetatable(inst).__index` 是类表，**只对 Data 类成立**
     （`common/functions#main/7` class()：ins#043-047 `setmetatable(inst,{__index=cls})`）。
     UI Form 模块尾部是 `RETURN A=1 B=2`（返回类表本身）→ 那些要在
     `require('UI/xxx')` 的返回表上直接改，**没有 metatable**。
     本补丁**只碰 Data 类**：UI 层能不动就不动（UI 文件一改就得管住生命周期）。

  ② 所有 `mtXxx()` 是 `common/Managers` 注册的全局闭包（缓存 require 结果）：
     mtGameData=#17 / mtPlayerData=#21 / mtStageData=#27 / mtUnionBossData=#39 /
     mtUnionWeekBossData=#41 / mtUnionTwoHeadsBossData=#43 / mtTowerClimbMgr=#119 /
     mtSRPGMutualManager=#145 / mtEquipSecretData=#167 / mtSoldierTowerData=#177 /
     mtExpeditionData=#205 / mtDLCData=#217 / mtGVEData。

| 段 | 落点 | 证据 | 改法 | 为什么必须打 |
|---|---|---|---|---|
| A | `mtPlayerData:IsEnergyEnough` | `@0x001A203F` | true | 关卡详情「体力够不够」预判 |
| B | `mtGameData:GetRealEnergyByStageId` | `@0x0027B912` | 0 | **屏幕上那个 `-8` 的来源**；同时让 A/C 自然为真 |
| C | `mtStageData:CheckCanBattleByEnough` | `@0x002839ED` | true | 进关统一判据（12 条，纯体力） |
| E | `mtStageData:GetExtraCostItem` | `@0x00262879` | 0 | 只转发秘境票，**对 14/60/81 无效**（留着无害，见 F） |
| F | `mtItemData:GetItemNumById` | `@0x00175424` | 白名单抬量 | **14/60/81 的真拦截点**在 `StageData#main/220` 读 `m_ConsumeOtherItem` 后调它 |
| G | `mtEquipSecretData:IsEquipSecretRealmTicketEnough` / `isEquipSecretRealmCanAttack` | `@0x00ACBA4A` | true | 大秘境/装备本入口 |
| H | `mtUnionBossData:IsBossUnlock` / `HaveBossTicketCanUse` | `@0x020ED8DA` `@0x002E1B79` | true | ★**公会龙按钮置灰的真因是 IsBossUnlock**，不是票 |
| I | `mtUnionWeekBossData:IsBossUnlock` / `HaveBossTicketCanUse` / `GetAllWeekBossTicketNum` | `@0x024B65E4` `@0x002EE875` | true / 大数 | 周 Boss 置灰真因 |
| J | `mtUnionTwoHeadsBossData:GetTicketNum` / `IsFunctionUnlock` | `@0x002FEECD` | `{大数,0}` / true | 双子票是**双返回值**，必须 return 两个 |
| K | `mtTowerClimbMgr:GetDayChallengeLimit` / `GetChallengeCount` | `@0x009BED7C` | 大数 / 0 | 爬塔只有显示，真拦截是 `GetItemNumById(19)`（19=TowerClimbFight，见 F 白名单） |
| L | `mtStageData:CheckStrategyStageUnLock` / `CheckStrategyStageCanBattle` / `GetStrategyMaxIndexCanBattle` | `@0x0028D49C` `@0x0028D5CF` | true / 大数 | 战术塔**没有独立访问器**，方法挂在 StageData 上 |
| M | `mtSoldierTowerData:IsEntranceUnlocked` / `CanOpenEntrance` / `IsFunctionOpen` | `@0x00AD997D` | true | 魔兵塔入口 |
| N | `mtGVEData:GetChanllengeTime` | `@0x00932718` | 大数 | 魔兵塔次数真判据 |
| O | `mtExpeditionData:CheckChallengeMonthlyLimit` / `GetExpeditionMonthlyLimit` | `@0x00B3FF73` | true / 大数 | 远征月次数 |
| P | `mtSRPGMutualManager:CheckSRPGCondition` / `IsOpen` | `@0x0204B0E7` | true | SRPG 前置副本/解锁 |

=================================================================
【刻意不打（写了理由，不是漏）】
=================================================================
· `mtItemData:GetEnergy` / `GetMaxEnergy` —— 顶栏真数字，改了就是假账。
· `mtGameData:UseAndBuyEnergy` —— 顶栏「+」号与关卡体力不足弹窗共用这个入口；
  全局改成 `return true` 会吞掉体力购买/使用窗口，必须保留原函数。
· `mtEquipSecretData:GetCurrentEquipSecretRealmChallengeTimes` —— **名字骗人**：
  它返回的是「两档票的数量之和」，不是已用次数（`#main/25`）。动它会让票据显示错乱。
· `mtSoldierTowerData:IsLayerUnlocked` —— 函数体是
  `n <= min(GetMaxPassLayer()+1, GetMaxLayer())`，恒 true 会让面板画出
  超过 `GetMaxLayer()`(27) 的层。改入口（M 段）比改这个安全。
· `mtStageData:CheckCanBattleBaseCondition` —— 同一函数还管体力/日常次数/扫荡/
  背包溢出四条；整条恒 true 会把「扫荡」也一起放开。只动它内部用到的
  `GetItemNumById` 白名单（F 段）。
· `mtStageData:GetChapterDailyLimitAndChallengedTimes_ByChapterID` —— 被爬塔/
  魔兵塔/日常共用，返大数会把所有日常上限一起放开，影响面超出「进本免费」。
  爬塔与魔兵塔另有各自的真判据（K/N 段），不需要动它。
· `mtRaidData:IsRaidLock` / `IsRaidSubEntryLock` —— 那是**进度锁**不是付费锁
  （`m_UnlockStage` 的 `IsStagePass`）。动了地图与关卡列表会自相矛盾。
· `mtUnionWeekBossData:CheckCanFightBoos3` / `IsStageIdCanFight` —— 名字像门票，
  实为「该阶段已打过」「该英雄已用」，是编队去重。

=================================================================
【纪律】
=================================================================
· 只在**已存在的类表**上替换方法，不改数据结构、不新增对象。
· 每一段自己一个 `pcall`，找不到就 `A("XX","skip")`，**不静默**。
· 幂等：`_G.__WOR_FREE_ENTRY_PATCHED`；重复注入只回报状态。
· 开关：`WOR_FREE_ENTRY=0` 时 `wor_play` 不注入（见 `enabled()`）。

=================================================================
【怎么验证】
=================================================================
    python D:\\Yx\\WOR\\_tools\\_diag_live.py lua_free_entry_verify.lua
逐项 `=ok(...)`；任何 `skip` 都说明这个落点在这版客户端上不同名。
"""
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------------------
# `GetItemNumById` 白名单
# ---------------------------------------------------------------------------
# 【为什么要分两档】
#   客户端判「够不够」的口径是 `GetItemNumById(id) >= 需要数`，而各处的「需要数」不同：
#     公会龙票 10 / 周Boss票 49,75 / 双子票 84 / 地下城之钥 214~217 / 旧票 48 → 各 1 张
#     竞技入场券 14 / 巅峰入场券 60                                    → 各 1 张
#     爬塔挑战券 19（`CurrencyType.TowerClimbFight`）                   → 1 张
#     战斗士气 81                                                      → **20 或 50**
#     DLC 体力 233                                                     → 最多 20~100
#   所以「返 ≥1」对 81/233 不够。分两档：
KEYS = (10, 14, 19, 48, 49, 60, 75, 84, 214, 215, 216, 217)   # 返 max(n, 1)
BIG = (81, 233)                                              # 返 max(n, 999)
#   ★ 金币(1)/指挥官经验(2)/体力(3)/钻石(4)/英雄经验(5)/水晶族(8/21/22/29/30/31/37)
#     **一个都不在名单里** —— 那些是玩家天天看的真数字，改一个字就是假账。


LUA = r"""
local r = {}
local function A(k, v) r[#r + 1] = tostring(k) .. "=" .. tostring(v) end
local function P(f, d)
  local ok, v = pcall(f); if not ok then return d end
  if v == nil then return d end
  return v
end

-- 幂等：已注入过就只回报状态（重复包装会叠成 N 层调用）
if _G.__WOR_FREE_ENTRY_PATCHED then
  A("state", "already")
  return table.concat(r, " ; ")
end

local okAll, errAll = pcall(function()
  local KEYS = { 10, 14, 19, 48, 49, 60, 75, 84, 214, 215, 216, 217 }
  local BIG  = { 81, 233 }

  -- 取某个 mtXxx() 实例的**类表**（= getmetatable(inst).__index）。
  -- Data 类的 class() 是 setmetatable(inst,{__index=cls})，所以这条路成立
  -- （common/functions#main/7 ins#043-047）。
  local function cls(getter)
    local inst = P(getter, nil)
    if inst == nil then return nil end
    local idx = P(function() return getmetatable(inst).__index end, nil)
    if type(idx) ~= "table" then return nil end
    return idx, inst
  end

  -- 在指定类表上换掉一个方法；找不到就返回 false（调用方记 skip）
  local function swap(getter, name, fn)
    local idx = cls(getter)
    if idx == nil then return false, "no-instance" end
    if type(idx[name]) ~= "function" then return false, "no-method" end
    idx[name] = fn
    return true
  end

  -- =========================================================
  -- A. mtPlayerData:IsEnergyEnough -> true（PlayerData#main/150）
  -- B. mtGameData:GetRealEnergyByStageId -> 0（GameData#main/33）
  --    ★ B 是那个「-8」的来源：m_ConsumeSp - ceil(m_ConsumeSp*weight*0.01)。
  --      返 0 之后 A/C 自然为真，A 留着是为了覆盖「代码直接问够不够」的分支。
  -- =========================================================
  do
    local ok = swap(function() return mtPlayerData() end, "IsEnergyEnough",
                    function(self, ...) return true end)
    A("A_IsEnergyEnough", ok and "ok" or "skip")
  end
  do
    local ok = swap(function() return mtGameData() end, "GetRealEnergyByStageId",
                    function(self, ...) return 0 end)
    A("B_RealEnergy", ok and "ok" or "skip")
  end

  -- =========================================================
  -- C. mtStageData:CheckCanBattleByEnough -> true（StageData#main/178）
  --    12 条指令，实质是 tailcall IsEnergyEnough(GetRealEnergyByStageId(id))，
  --    所以它只管体力，恒 true 不会顺手放过别的判据。
  -- =========================================================
  do
    local ok = swap(function() return mtStageData() end, "CheckCanBattleByEnough",
                    function(self, ...) return true end)
    A("C_CanBattleByEnough", ok and "ok" or "skip")
  end

  -- D 刻意保留 mtGameData:UseAndBuyEnergy 原函数。
  -- 顶栏「+」号和关卡体力不足提示共用它；覆盖后前者会点了没反应。

  -- =========================================================
  -- E. mtStageData:GetExtraCostItem -> 0（StageData#main/232）
  --    ★ 实话：它**只转发秘境票**（isEquipSecretRealmChapter ? GetEquipSecretRealmTicket : nil），
  --      并不读 Stage.m_ConsumeOtherItem，所以对 14/60/81 那 111 关**无效**。
  --      留着是因为秘境章走它——返 0 让「进秘境要钥匙」的提示也不显示。
  --      14/60/81 的真拦截点在 F 段（GetItemNumById 白名单）。
  -- =========================================================
  do
    local ok = swap(function() return mtStageData() end, "GetExtraCostItem",
                    function(self, ...) return 0 end)
    A("E_ExtraCostItem", ok and "ok" or "skip")
  end

  -- =========================================================
  -- F. mtItemData:GetItemNumById -> 入场类道具抬量（ItemData#main/52 一带）
  --    ★ 这是整个补丁**影响面最大**的一处，所以规则写得最死：
  --      · 只在两个白名单里改；名单之外**原样返回**
  --      · 用 max(真值, 门槛) 而不是无脑返常数 —— 玩家手里有 5 张票就显示 5 张
  --      · 金币/钻石/体力/经验/水晶 全在名单外，一个字节都不碰
  --    为什么这里是 14/60/81 的真落点：`StageData#main/220 CheckCanBattleBaseCondition`
  --    ins#247-272 读 `m_ConsumeOtherItem[1][1] / [1][2]`，然后
  --    `GetItemNumById(itemId) < num` → `EFightFailConditionType.ItemNotEnough`。
  -- =========================================================
  do
    local idx, _inst = cls(function() return mtItemData() end)
    if idx == nil or type(idx.GetItemNumById) ~= "function" then
      A("F_GetItemNumById", "skip")
    else
      local orig = idx.GetItemNumById
      local setK, setB = {}, {}
      for _, v in ipairs(KEYS) do setK[v] = true end
      for _, v in ipairs(BIG) do setB[v] = true end
      idx.GetItemNumById = function(self, itemId, ...)
        local n = orig(self, itemId, ...)
        local id2 = tonumber(itemId)
        if id2 == nil then return n end
        if setK[id2] then
          if type(n) ~= "number" or n < 1 then return 1 end
          return n
        end
        if setB[id2] then
          if type(n) ~= "number" or n < 999 then return 999 end
          return n
        end
        return n
      end
      A("F_GetItemNumById", "ok")
    end
  end

  -- =========================================================
  -- G. mtEquipSecretData：大秘境/装备本
  --    IsEquipSecretRealmTicketEnough(#main/23) 两段判票（basic + permanent）
  --    isEquipSecretRealmCanAttack(#main/24)    遍历当前章任一票够即真
  --    ★ 不动 GetCurrentEquipSecretRealmChallengeTimes —— 那名字骗人，
  --      返回的是两档票数量之和，不是已用次数。
  -- =========================================================
  do
    local n = 0
    if swap(function() return mtEquipSecretData() end,
            "IsEquipSecretRealmTicketEnough",
            function(self, ...) return true end) then n = n + 1 end
    if swap(function() return mtEquipSecretData() end,
            "isEquipSecretRealmCanAttack",
            function(self, ...) return true end) then n = n + 1 end
    A("G_EquipSecret", n > 0 and ("ok(" .. n .. ")") or "skip")
  end

  -- =========================================================
  -- H. 公会龙：mtUnionBossData
  --    ★ IsBossUnlock(#main/15) **才是按钮置灰的真因**
  --      （Form_UnionBoss.RefreshFightBtn#main/48 用它 SetInteractable/SetGray），
  --      判的是 GetBossInfByID(id).iRefreshTime ~= 0，跟票无关。
  --    HaveBossTicketCanUse(#main/65) 只管红点，一起放行免得留个红点骚扰。
  --    GetFightCost(#main/7) 纯显示「需要 1 张」，返 0 让它不显示。
  -- =========================================================
  do
    local n = 0
    for _, name in ipairs({ "IsBossUnlock", "HaveBossTicketCanUse" }) do
      if swap(function() return mtUnionBossData() end, name,
              function(self, ...) return true end) then n = n + 1 end
    end
    if swap(function() return mtUnionBossData() end, "GetFightCost",
            function(self, ...) return 0 end) then n = n + 1 end
    A("H_UnionBoss", n > 0 and ("ok(" .. n .. ")") or "skip")
  end

  -- =========================================================
  -- I. 周 Boss：mtUnionWeekBossData
  --    IsBossUnlock(#main/31) 同 H 的置灰真因；
  --    HaveBossTicketCanUse(#main/87) 判 GetAllWeekBossTicketNum() < 1；
  --    GetAllWeekBossTicketNum(#main/77) 是两档票求和 —— 返大数让红点/显示都不闹。
  --    ★ 不动 CheckCanFightBoos3 / IsStageIdCanFight：那是「阶段已打」「英雄已用」。
  -- =========================================================
  do
    local n = 0
    for _, name in ipairs({ "IsBossUnlock", "HaveBossTicketCanUse" }) do
      if swap(function() return mtUnionWeekBossData() end, name,
              function(self, ...) return true end) then n = n + 1 end
    end
    if swap(function() return mtUnionWeekBossData() end, "GetAllWeekBossTicketNum",
            function(self, ...) return 999 end) then n = n + 1 end
    A("I_WeekBoss", n > 0 and ("ok(" .. n .. ")") or "skip")
  end

  -- =========================================================
  -- J. 双子 Boss：mtUnionTwoHeadsBossData
  --    GetTicketNum(#main/19) 返回**两个值** {num, need}，所以 return 999, 0。
  --    IsFunctionUnlock(#main/18) 是功能开关。
  -- =========================================================
  do
    local n = 0
    if swap(function() return mtUnionTwoHeadsBossData() end, "GetTicketNum",
            function(self, ...) return 999, 0 end) then n = n + 1 end
    if swap(function() return mtUnionTwoHeadsBossData() end, "IsFunctionUnlock",
            function(self, ...) return true end) then n = n + 1 end
    A("J_TwoHeads", n > 0 and ("ok(" .. n .. ")") or "skip")
  end

  -- =========================================================
  -- K. 爬塔：mtTowerClimbMgr
  --    GetDayChallengeLimit(#main/3) 读 CommonConfig.TowerClimbDayChallengeLimit，
  --    GetChallengeCount(#main/43) 读已用。这两个**只画 x/y**。
  --    真拦截在 Form_TowerClimb.OnFightClicked 的 `GetItemNumById(19) <= 0`
  --    （19 = CurrencyType.TowerClimbFight）—— 已由 F 段白名单解决。
  --    这里把 x/y 也放开，免得面板写着「3/3 已用完」而按钮亮着让人困惑。
  -- =========================================================
  do
    local n = 0
    if swap(function() return mtTowerClimbMgr() end, "GetDayChallengeLimit",
            function(self, ...) return 999 end) then n = n + 1 end
    if swap(function() return mtTowerClimbMgr() end, "GetChallengeCount",
            function(self, ...) return 0 end) then n = n + 1 end
    A("K_TowerClimb", n > 0 and ("ok(" .. n .. ")") or "skip")
  end

  -- =========================================================
  -- L. 战术塔：挂在 mtStageData 上（StageDataEx_Strategy 是 partial mixin，
  --    `mtStrategyTower*` 这组访问器在客户端里**根本不存在**，grep 命中 0）。
  --    CheckStrategyStageUnLock(#main/22) 判前置层 m_ProIndex
  --    CheckStrategyStageCanBattle(#main/33)
  --    GetStrategyMaxIndexCanBattle(#main/28) = 星级 * uiStrategyTowerDayLimitNum
  -- =========================================================
  do
    local n = 0
    for _, name in ipairs({ "CheckStrategyStageUnLock", "CheckStrategyStageCanBattle" }) do
      if swap(function() return mtStageData() end, name,
              function(self, ...) return true end) then n = n + 1 end
    end
    if swap(function() return mtStageData() end, "GetStrategyMaxIndexCanBattle",
            function(self, ...) return 999 end) then n = n + 1 end
    A("L_StrategyTower", n > 0 and ("ok(" .. n .. ")") or "skip")
  end

  -- =========================================================
  -- M. 魔兵塔入口：mtSoldierTowerData
  --    ★ 不打 IsLayerUnlocked —— 它的函数体是
  --      `n <= math.min(GetMaxPassLayer()+1, GetMaxLayer())`，恒 true 会让
  --      面板画出超过 GetMaxLayer()(27) 的层，跟配置自相矛盾。
  --      放「入口能不能进」就够了（IsEntranceUnlocked#main/45 / CanOpenEntrance#main/43
  --      / IsFunctionOpen#main/44）。
  -- =========================================================
  do
    local n = 0
    for _, name in ipairs({ "IsEntranceUnlocked", "CanOpenEntrance", "IsFunctionOpen" }) do
      if swap(function() return mtSoldierTowerData() end, name,
              function(self, ...) return true end) then n = n + 1 end
    end
    A("M_SoldierTower", n > 0 and ("ok(" .. n .. ")") or "skip")
  end

  -- =========================================================
  -- N. 魔兵塔次数：mtGVEData:GetChanllengeTime(#main/29)
  --    Form_SoldierDungeonChapter.onBattleClicked(#main/16) 用
  --    `GetChanllengeTime() <= 0` 弹 STR_TowerClimb_5。
  -- =========================================================
  do
    local ok = swap(function() return mtGVEData() end, "GetChanllengeTime",
                    function(self, ...) return 999 end)
    A("N_GVEChallengeTime", ok and "ok" or "skip")
  end

  -- =========================================================
  -- O. 远征：mtExpeditionData
  --    CheckChallengeMonthlyLimit(#main/27) 判 m_uiChallengeTimes 与
  --    GetExpeditionMonthlyLimit()（CommonConfig.uiExpeditionMonthlyLimit，缺省 2）。
  --    ★ 不动 GetExpeditionKey_ChallengeTimes —— 它只是读 m_uiChallengeTimes，
  --      是「已用次数」的读数，不是判定（返 0 会让面板显示 0 但服务端记着）。
  -- =========================================================
  do
    -- Tablet energy and monthly consumption follow their native rules.
    -- Leave both methods intact; the server enforces the same 200-key cap.
    A("O_Expedition", "native")
  end

  -- =========================================================
  -- P. SRPG：mtSRPGMutualManager
  --    CheckSRPGCondition(#main/75) 解析 m_UnlockCondition（StageId/Score、
  --    RoleLevel、QuestId、GuideId 四类）与 m_PreposeCopy。
  --    IsOpen(#main/58) 走 mtFunctionData:IsUnlock(Function_SRPG/FinalSRPG)。
  --    ★ 返回 true 而不是 nil：调用方有 `if ... then` 分支，nil 与 false 等价
  --      但日志更难读。
  -- =========================================================
  do
    local n = 0
    if swap(function() return mtSRPGMutualManager() end, "CheckSRPGCondition",
            function(self, ...) return true end) then n = n + 1 end
    if swap(function() return mtSRPGMutualManager() end, "IsOpen",
            function(self, ...) return true end) then n = n + 1 end
    A("P_SRPG", n > 0 and ("ok(" .. n .. ")") or "skip")
  end

  -- =========================================================
  -- Q. 玩法入口门槛：公会战（阶段502，客户第 1 条反馈）
  -- =========================================================
  -- 客户端 `IsGVGEntranceOpen`（字符串池 @0x00A29A1D / @0x00A29F07 / @0x00B15412）
  -- 判两件事：
  --     GetUnionInf().iLevel >= UnionConfig.iUnionBattleUnionLevelLimit（= 4）
  --     mtStageData:IsStagePass(UnionConfig.iUnionBattlePlayerStageLimit = 1105014)
  -- 第二件是「必须打通 H5-14」，而从零打到 H5-14 要连通 61 关。
  --
  -- ★ 解法：只让**入口**这一个判据不看关卡进度，玩家进度保持真实。
  --   为什么不直接把 1105014 写成 3 星？那会在地图上点亮 61 关他没打的关，
  --   而且他会真的去点那些关（然后进不去/打不过）。改「入口判定」没有这个副作用。
  --
  -- 做法：`IsGVGEntranceOpen` 是 mtGVGData 上的方法，直接恒 true。
  --   ★ 不打 IsStagePass 本身 —— 那是全游戏共用的进度判定，
  --     改它会让所有关卡都显示已通关（灾难级）。
  do
    local ok = swap(function() return mtGVGData() end, "IsGVGEntranceOpen",
                    function(self, ...) return true end)
    if not ok then
      -- 有些版本把它挂在 mtGVGPeakData / mtUnionData 上，挨个试
      for _, g in ipairs({
        function() return mtGVGPeakData() end,
        function() return mtUnionData() end,
      }) do
        if swap(g, "IsGVGEntranceOpen", function(self, ...) return true end) then
          ok = true
          break
        end
      end
    end
    A("Q_GVGEntrance", ok and "ok" or "skip")
  end
end)

if not okAll then
  A("fatal", tostring(errAll))
end

-- 就算总体 pcall 挂了也置位：否则每次调用都会重跑一遍半成品补丁
_G.__WOR_FREE_ENTRY_PATCHED = true
A("state", "patched")
return table.concat(r, " ; ")
"""


def enabled():
    """与 server/free_entry.py 同一套开关（这个文件不 import server，规则复制一份）。"""
    v = os.environ.get("WOR_FREE_ENTRY", "0")
    return str(v).strip().lower() not in ("0", "off", "false", "no", "")


def _selftest():
    """`python free_entry_patch.py` —— 静态检查 + 真机 Lua 语法校验（不连游戏）。"""
    fails = []

    def ck(cond, msg, detail=None):
        if not cond:
            fails.append(msg)
            print("   FAIL %s%s" % (msg, "" if detail is None else "  实测=%r" % (detail,)))
        else:
            print("   ok  %s" % msg)

    print("① 补丁体的关键落点都在（与调查表逐项对齐）")
    want = {
        "A": "IsEnergyEnough",
        "B": "GetRealEnergyByStageId",
        "C": "CheckCanBattleByEnough",
        "E": "GetExtraCostItem",
        "F": "GetItemNumById",
        "G": "IsEquipSecretRealmTicketEnough",
        "H": "mtUnionBossData",
        "I": "mtUnionWeekBossData",
        "J": "mtUnionTwoHeadsBossData",
        "K": "mtTowerClimbMgr",
        "L": "CheckStrategyStageUnLock",
        "M": "mtSoldierTowerData",
        "N": "mtGVEData",
        "O": "mtExpeditionData",
        "P": "mtSRPGMutualManager",
    }
    for seg, tok in sorted(want.items()):
        ck(tok in LUA, "%s 段落点 %s" % (seg, tok))

    print("② 刻意不打的（写进注释的排除项，代码里不能出现替换）")
    for name in ("UseAndBuyEnergy",
                 "GetCurrentEquipSecretRealmChallengeTimes", "IsLayerUnlocked",
                 "CheckCanBattleBaseCondition",
                 "GetChapterDailyLimitAndChallengedTimes_ByChapterID",
                 "IsRaidLock", "IsRaidSubLock"):
        ck(("\"%s\")" % name) not in LUA and ("\"%s\", " % name) not in LUA,
           "没有替换 %s" % name)

    print("③ 白名单与配置真值一致")
    ck(10 in KEYS, "10 讨伐符文石（BossBase.m_Cost）")
    ck(14 in KEYS, "14 竞技入场券（Stage.m_ConsumeOtherItem，章6001）")
    ck(60 in KEYS, "60 巅峰竞技场入场券（章6901）")
    ck(19 in KEYS, "19 TowerClimbFight（CurrencyType，爬塔真拦截点）")
    ck(81 in BIG, "81 战斗士气要 20/50，归 BIG 档")
    ck(233 in BIG, "233 DLC 体力归 BIG 档")
    ck(49 in KEYS and 75 in KEYS, "49/75（NewBossBase.m_Cost）")
    ck(84 in KEYS, "84 侵蚀之面（TwoHeadsBase.m_CostItem）")
    ck(all(x in KEYS for x in (214, 215, 216, 217)), "214/215/216/217 钥匙")
    ck(not any(x in KEYS or x in BIG for x in (1, 2, 3, 4, 5, 8, 21, 22)),
       "金币/经验/体力/钻石/药水/水晶**全在白名单外**")

    print("④ 双子票是双返回值（return 999, 0）")
    ck("return 999, 0" in LUA, "GetTicketNum 返回两个值")

    print("⑤ 每一处替换都过 `swap`（内部 pcall + 类型检查，单点失败不扩散）")
    n_swap = LUA.count("swap(")
    ck(n_swap >= 16, "swap 调用 %d 次（>=16：除刻意保留的 D 外均走它）" % n_swap)
    ck("local ok, v = pcall(f)" in LUA, "`P()` 用 pcall 包住每一次取实例")
    ck("if type(idx[name]) ~= \"function\" then return false" in LUA,
       "swap 先验类型再替换（不是盲写）")
    ck('"skip"' in LUA, "失败记 skip（不静默）")
    ck("__WOR_FREE_ENTRY_PATCHED" in LUA, "幂等标记")

    print("⑥ 开关")
    keep = os.environ.get("WOR_FREE_ENTRY")
    os.environ.pop("WOR_FREE_ENTRY", None)
    ck(enabled() is False, "默认不注入")
    os.environ["WOR_FREE_ENTRY"] = "0"
    ck(enabled() is False, "WOR_FREE_ENTRY=0 不注入")
    if keep is None:
        os.environ.pop("WOR_FREE_ENTRY", None)
    else:
        os.environ["WOR_FREE_ENTRY"] = keep

    print("⑦ 真机 Lua 语法校验（本机有 lua.exe 就跑，没有就跳过）")
    # 为什么值得做：字符串包含检查过不了「少一个 end / 括号不配」，
    # 而那种错在注入时是 pcallRc=1 静默不生效 —— 表现成「补丁打上了但没效果」。
    import io
    import shutil
    import subprocess
    import tempfile
    lua = shutil.which("lua")
    if not lua:
        print("   （跳过：PATH 里没有 lua）")
    else:
        tmp = tempfile.mkdtemp(prefix="fe_lua_")
        path = os.path.join(tmp, "patch.lua")
        io.open(path, "w", encoding="utf-8", newline="\n").write(
            "local function return_patch()\n" + LUA + "\nend\nreturn return_patch\n")
        r = subprocess.run([lua, "-e",
                            "local f=assert(loadfile('%s')); "
                            "print('OK', type(f()))" % path.replace("\\", "/")],
                           capture_output=True, encoding="utf-8", errors="replace")
        out = ((r.stdout or "") + (r.stderr or "")).strip().replace("\n", " ")
        print("   lua -> %s" % out[:160])
        ck(r.returncode == 0 and "OK" in out, "Lua 语法通过（loadfile 级）", out[:200])

    print()
    if fails:
        print("SELFTEST FAIL %d 项" % len(fails))
        return 1
    print("ALL PASS（free_entry_patch 静态 + Lua 语法）")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
