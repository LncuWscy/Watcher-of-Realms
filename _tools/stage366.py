# -*- coding: utf-8 -*-
"""阶段366：自动安装时间补丁并观察业务链（关键验证）。

流程：
  1. 起服务端（RL102=V2 + Push_ServerTime）
  2. 等到 10101 到达
  3. attach 到游戏，arm366(内联补丁)
  4. 等客户端自己走完 10102 -> _RoleInit -> 34 条 GetList
  5. 统计请求链是否继续增长

用法：
    python stage366.py [秒数=100]
"""
import io
import json
import os
import re
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

# 包根按 __file__ 推，不写死（搬到别人机器才跑得起来）
import _portroot
TOOLS = _portroot.TOOLS
DOCS = _portroot.DOCS
ROOT = _portroot.ROOT


def legacy_network_probes_enabled():
    """The stage 86/168 hooks contain RVAs that are valid only for 1.6.39."""
    assembly = os.path.join(ROOT, "GameAssembly.dll")
    try:
        return os.path.getsize(assembly) < 95_000_000
    except OSError:
        return False

KILL_GAME = (
    "Get-Process -ErrorAction SilentlyContinue | "
    "Where-Object {$_.ProcessName -like '*Watcher*'} | Stop-Process -Force"
)
KILL_GS = (
    "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
    "Where-Object {$_.CommandLine -like '*gsdk_srv.py*'} | "
    "ForEach-Object { $_.ProcessId } | ForEach-Object { Stop-Process -Id $_ -Force }"
)

# 时间补丁（与 lua_patch365.lua 同源，压缩为单行注入）
PATCH = r"""
do
  local ok, err = pcall(function()
    local td = mtTimeData()
    local DAY = 86400
    local real = CS.UnityEngine.Time.realtimeSinceStartup

    local function nowMs()
      return os.time() * 1000
    end

    if not _G.__WOR_SAFE_OS_TIME and type(os) == "table"
       and type(os.time) == "function" and type(rawset) == "function" then
      local originalOsTime = os.time
      local function safeOsTime(date)
        local ok, result
        if date == nil then
          ok, result = pcall(originalOsTime)
        else
          ok, result = pcall(originalOsTime, date)
        end
        if ok then return result end
        local message = tostring(result)
        if not string.find(message, "time result cannot be represented in this installation", 1, true) then
          error(result, 0)
        end
        _G.__WOR_BAD_SERVER_DATE_COUNT = (_G.__WOR_BAD_SERVER_DATE_COUNT or 0) + 1
        if not _G.__WOR_BAD_SERVER_DATE_LOGGED then
          _G.__WOR_BAD_SERVER_DATE_LOGGED = true
          pcall(function()
            CS.UnityEngine.Debug.LogWarning(string.format(
              "[WOR] os.time rejected an out-of-range date (%s-%s-%s); using epoch 0",
              tostring(type(date) == "table" and date.year or "?"),
              tostring(type(date) == "table" and date.month or "?"),
              tostring(type(date) == "table" and date.day or "?")))
          end)
        end
        return 0
      end
      local installed = pcall(rawset, os, "time", safeOsTime)
      if installed then _G.__WOR_SAFE_OS_TIME = true end
    end

    if td.m_ServerTimeSync == nil or td.m_ServerTimeSync == 0 then
      td.m_ServerTimeSync = nowMs()
    end
    td.m_ServerTimeSinceStartUp = real
    td.m_ServerTimeGMTOff = 480
    td.m_GmtOffsetServerTime2Local = 0

    local idx = getmetatable(td).__index

    -- Windows mktime rejects local times just before the Unix epoch.
    if not idx.__WOR_EPOCH_DATE_COMPAT and type(idx.GetServerTimeByDate) == "function" then
      local original = idx.GetServerTimeByDate
      idx.GetServerTimeByDate = function(self, date)
        if type(date) == "table" and date.year == 1970 and date.month == 1 and date.day == 1 then
          local nextDay = {}
          for key, value in pairs(date) do nextDay[key] = value end
          nextDay.day, nextDay.isdst = 2, false
          local ok, result = pcall(function()
            return os.time(nextDay) - DAY + self:GetGmtOffsetServerTime2Local()
          end)
          if ok then return result end
        end
        local ok, result = pcall(original, self, date)
        if ok then return result end
        local message = tostring(result)
        if not string.find(message, "time result cannot be represented in this installation", 1, true) then
          error(result, 0)
        end
        _G.__WOR_BAD_SERVER_DATE_COUNT = (_G.__WOR_BAD_SERVER_DATE_COUNT or 0) + 1
        if not _G.__WOR_BAD_SERVER_DATE_LOGGED then
          _G.__WOR_BAD_SERVER_DATE_LOGGED = true
          pcall(function()
            CS.UnityEngine.Debug.LogWarning(string.format(
              "[WOR] GetServerTimeByDate out-of-range input (%s-%s-%s); using epoch 0",
              tostring(type(date) == "table" and date.year or "?"),
              tostring(type(date) == "table" and date.month or "?"),
              tostring(type(date) == "table" and date.day or "?")))
          end)
        end
        return 0
      end
      idx.__WOR_EPOCH_DATE_COMPAT = true
    end

    local function currentMS(self)
      local v = self.m_ServerTimeSync
      if type(v) ~= "number" then
        v = nowMs()
        self.m_ServerTimeSync = v
      end
      if v < 1e11 then
        v = v * 1000
      end

      local started = self.m_ServerTimeSinceStartUp
      local current = CS.UnityEngine.Time.realtimeSinceStartup
      if type(started) ~= "number" or started > current then
        started = current
        self.m_ServerTimeSinceStartUp = started
      end
      return v + math.max(0, current - started) * 1000
    end

    local function getS(self)
      local v = currentMS(self)
      if v > 1e11 then
        return math.floor(v / 1000)
      end
      return math.floor(v)
    end

    local function getMS(self)
      return math.floor(currentMS(self))
    end

    local names = {
      "GetServerTimeS", "GetServerTime", "GetServerTimeMS",
      "GetServerTimeSinceStartUp", "GetServerTimeMs",
    }
    for _, n in ipairs(names) do
      if type(idx[n]) == "function" then
        idx[n] = getS
      end
    end
    if type(idx.GetServerTimeMS) == "function" then
      idx.GetServerTimeMS = getMS
    end

    -- 下月 1 日 0 点（必须是未来时间，否则 RegisterMonthCrossZero 递归爆栈）
    local nextMonth = getS(td) + 30 * DAY
    local fnNames = {
      "GetServerTimeNextMonthFirstDay0Clock",
      "GetServerTimeNextMonthFirstDayZeroClock",
      "GetNextMonthFirstDay0Clock",
    }
    for _, n in ipairs(fnNames) do
      if type(idx[n]) == "function" then
        idx[n] = function()
          return nextMonth
        end
      end
    end
  end)
end


-- 新档需要客户端原生 GameGuide 驱动开场剧情、编队与首战。
-- 旧版为了绕过缺少进度协议而全局禁用引导；现在服务端按存档区分新老档，
-- 该兼容补丁停用，让客户端依据 bNewRole 和本地进度运行原生流程。
if not rawget(_G, "__WOR_ENABLE_TUTORIAL") then
  local ok, err = pcall(function()
    local gg = mtGameGuide()
    local idx = getmetatable(gg).__index

    -- ① 「是否正在引导」——主城卡死的主因，强制 false
    if type(idx.IsRunningGuide) == "function" then
      idx.IsRunningGuide = function()
        return false
      end
    end

    -- ② 剧情/任务类引导标记为已完成（这些会挡住主城）
    local markDone = {
      "IsMissionGuideEnd", "IsStoryGuideEnd",
      "IsQuestGuideEnd", "IsSingletonGuideEnd",
    }
    for _, n in ipairs(markDone) do
      if type(idx[n]) == "function" then
        idx[n] = function()
          return true
        end
      end
    end

    -- ③ [阶段472 ★] 引导全部关掉 —— 一个都不留。
    --   原先这里有一份 KEEP 白名单（TryDoLevelGuide / TryDoMissionGuide /
    --   TryDoEnterFormSquadsGuide / TryDoBattleEnd* / TryDoCheckMissionGuide），
    --   本意是「只挡会卡主城的，保留战斗内引导」。但那几个入口正是每次进游戏
    --   弹「装备地下城开启了」这类剧情对话的来源 —— 剧情进度存在客户端
    --   m_saveData 里，服务端既不下发 Role_Init 的 mGuide、也不下发
    --   vLoginCGRecords(tag109)，所以客户端每次都判断成「没看过」，
    --   于是每局都重播。而补 mGuide 会让 Role_Init 走异常分支卡加载 64%（实测）。
    --   结论：本地私服不需要引导，直接全关，比补协议干净。
    local DISABLE = {
      -- 剧情 / 任务 / 奖励类
      "TryDoStoryGuide", "GetStoryGuide", "TryDoQuestRewardGuide",
      "TryDoMissionGuide", "TryDoCheckMissionGuide",
      -- 关卡 / 编队 / 战斗结算类（原先在 KEEP 里的，正是它们弹对话）
      "TryDoLevelGuide", "TryDoEnterFormSquadsGuide",
      "TryDoBattleEndGuide", "TryDoBattleEndActiveGuide",
      "TryDoBattleEndInfoGuide", "TryDoBattleFailedGuide",
      "TryDoBattleFileInfoGuide", "TryDoHeroLevelMaxGuide",
      "TruDoInterruptGuide", "IsNeedInterruptGuide",
      -- 其他会拉起脚本的入口
      "OnSingleton", "OnEnterBattle", "OnBattleEnd", "OnBattleEndActive",
      "OnBattleFailed", "OnHeroLevelMax", "OnClickUpgradeStar",
      "OnEnterFormSquads", "EnterFormGvgSquads", "EnterFormMainCity",
      "OnBattleBackToMain", "OnBattleEndShowToUpgradeStarBtn",
    }
    for _, n in ipairs(DISABLE) do
      if type(idx[n]) == "function" then
        idx[n] = function()
          return false
        end
      end
    end

    -- ③b 剧情播放通道：PlayPlot 直接不播（这条不是 TryDo* 命名，容易漏）。
    --   与此同时 m_curScript / IsRunning 永远保持「没有在跑」的状态，
    --   免得别处读它时因为 nil 崩掉。
    if type(idx.PlayPlot) == "function" then
      idx.PlayPlot = function()
        return true
      end
    end
    if type(idx.CreateScript) == "function" then
      idx.CreateScript = function()
        return nil
      end
    end
    if type(idx.IsRunningGuide) == "function" then
      idx.IsRunningGuide = function()
        return false
      end
    end
    for _, n in ipairs({ "IsMissionGuideEnd", "IsStoryGuideEnd",
                         "IsQuestGuideEnd", "IsSingletonGuideEnd" }) do
      if type(idx[n]) == "function" then
        idx[n] = function()
          return true
        end
      end
    end
    -- 实例字段也一并压住：有的地方直接读字段不走方法
    pcall(function()
      gg.m_curScript = nil
      gg.m_bStopBattleEndEvent = true
      gg.m_bShowMainCityUIWhenBackFromBattle = false
    end)

    _G.__WOR_GG_KEPT = "none(disabled-all)"
  end)
  _G.__WOR_GG_DONE = true
end


-- [阶段511 ★] N1-2 原生战斗教程入口漏调兜底。
--
-- 官服客户端已经完整内置 mission_1001002（ScriptId=3）：选中雷克斯、
-- 指定 (4,3) 落点、暂停/恢复、技能提示和检查点都由该脚本负责。离线链路的
-- 问题不是缺教程数据，而是进入 1001002 后偶发没有调用
-- GameGuide.OnEnterBattle(1001002)，于是原生脚本根本没有启动，玩家可以不战斗
-- 直接返回大厅。
--
-- 这里不重写教程，也不伪造完成状态：
--   1. 包装原入口，正常调用一旦出现就只记录、不干预；
--   2. 用客户端自己的 DataExchanger 确认已经处于 N1-2 战斗；
--   3. 若一小段稳定时间后入口仍未出现，仅补调一次原版 OnEnterBattle；
--   4. 离开战斗后重置本场状态，且其它关卡完全不进入该分支。
if rawget(_G, "__WOR_ENABLE_TUTORIAL")
   and not rawget(_G, "__WOR_N12_BATTLE_GUIDE_ENTRY_REPAIR") then
  local okRepair, repairErr = pcall(function()
    local gg = mtGameGuide()
    local mt = type(gg) == "table" and getmetatable(gg) or nil
    local class = type(mt) == "table" and mt.__index or nil
    if type(class) ~= "table"
       or type(class.OnEnterBattle) ~= "function"
       or type(class.Update) ~= "function" then
      return
    end

    local N12 = 1001002
    local originalOnEnterBattle = class.OnEnterBattle
    local originalUpdate = class.Update
    local state = {
      inBattle = false,
      observed = false,
      attempted = false,
      enteredAt = nil,
    }

    _G.__WOR_N12_BATTLE_GUIDE_ENTRY_STATE = state
    _G.__WOR_N12_BATTLE_GUIDE_ORIG_ON_ENTER = originalOnEnterBattle
    _G.__WOR_N12_BATTLE_GUIDE_ORIG_UPDATE = originalUpdate

    class.OnEnterBattle = function(self, stageId, ...)
      if tonumber(stageId) == N12 then
        state.observed = true
        state.observedCount = (state.observedCount or 0) + 1
      end
      return originalOnEnterBattle(self, stageId, ...)
    end

    class.Update = function(self, dt, ...)
      local results = table.pack(originalUpdate(self, dt, ...))
      local okTick, tickErr = pcall(function()
        state.updateCount = (state.updateCount or 0) + 1
        local exchanger = CS and CS.DataExchanger
          and CS.DataExchanger.Instance or nil
        if exchanger == nil then return end

        local inBattle = exchanger:IsInBattle() == true
        local stageId = tonumber(exchanger.m_iStageId)
        state.lastInBattle = inBattle
        state.lastStageId = stageId
        state.lastUpdateAt = tonumber(CS.UnityEngine.Time.realtimeSinceStartup)
        if not inBattle or stageId ~= N12 then
          state.inBattle = false
          state.observed = false
          state.attempted = false
          state.enteredAt = nil
          return
        end

        local now = tonumber(CS.UnityEngine.Time.realtimeSinceStartup)
        if type(now) ~= "number" then return end
        if not state.inBattle then
          state.inBattle = true
          state.enteredAt = now
          state.attempted = false
          -- OnEnterBattle 可能在 IsInBattle 置位前先被调用；这里故意不清
          -- observed，避免把正常入口误判成漏调后重复启动脚本。
        end

        local current = type(self) == "table" and rawget(self, "m_curScript") or nil
        if type(current) == "table"
           and current.m_ScriptName == "mission_1001002" then
          state.observed = true
        end
        if state.observed or state.attempted then return end
        if now - (state.enteredAt or now) < 0.10 then return end

        state.attempted = true
        local okEnter, enterErr = pcall(class.OnEnterBattle, self, N12)
        if okEnter then
          state.fallbackCount = (state.fallbackCount or 0) + 1
          _G.__WOR_N12_BATTLE_GUIDE_ENTRY_FALLBACKS =
            (_G.__WOR_N12_BATTLE_GUIDE_ENTRY_FALLBACKS or 0) + 1
        else
          state.lastError = tostring(enterErr):sub(1, 300)
          _G.__WOR_N12_BATTLE_GUIDE_ENTRY_ERROR = state.lastError
        end
      end)
      if not okTick then
        state.lastTickError = tostring(tickErr):sub(1, 300)
        _G.__WOR_N12_BATTLE_GUIDE_TICK_ERROR = state.lastTickError
      end
      return table.unpack(results, 1, results.n)
    end

    _G.__WOR_N12_BATTLE_GUIDE_ENTRY_REPAIR = true
  end)
  if not okRepair then
    _G.__WOR_N12_BATTLE_GUIDE_ENTRY_REPAIR_ERROR =
      tostring(repairErr):sub(1, 300)
  end
end


-- [阶段512 ★] N1-2 编队教程完成前禁止退出编队页。
--
-- 原版 enterformsquads_1001002 会强制玩家上阵雷克斯并点击开始战斗。
-- 离线存档曾把这段引导的 NodeSave(9) 提前写入，导致引导没有运行时仍可
-- 通过返回键或关闭键离开 Form_Squads。这里在真正的两个退出入口上加守卫，
-- 且只匹配“教程档 + N1-2 + 尚未通关 N1-2”，通关后自动恢复原逻辑。
if rawget(_G, "__WOR_ENABLE_TUTORIAL")
   and not rawget(_G, "__WOR_N12_SQUADS_BACK_GUARD") then
  local okGuard, guardErr = pcall(function()
    local okForm, FormSquads = pcall(require, "UI/Form_Squads")
    if not okForm or type(FormSquads) ~= "table" then return end

    local N12 = 1001002
    local function mustStayInN12(self)
      if type(self) ~= "table" or tonumber(self.m_BattleStageId) ~= N12 then
        return false
      end
      local passed = false
      pcall(function() passed = mtStageData():IsStagePass(N12) == true end)
      return not passed
    end

    local function protect(name)
      local original = FormSquads[name]
      if type(original) ~= "function" then return false end
      FormSquads[name] = function(self, ...)
        if mustStayInN12(self) then
          _G.__WOR_N12_SQUADS_BACK_BLOCKS =
            (_G.__WOR_N12_SQUADS_BACK_BLOCKS or 0) + 1
          _G.__WOR_N12_SQUADS_LAST_BLOCKED = name
          return
        end
        return original(self, ...)
      end
      return true
    end

    local protectedBack = protect("OnButtonBackClicked")
    local protectedClose = protect("OnBtnCloseClicked")
    if protectedBack or protectedClose then
      _G.__WOR_N12_SQUADS_BACK_GUARD = true
    end
  end)
  if not okGuard then
    _G.__WOR_N12_SQUADS_BACK_GUARD_ERROR = tostring(guardErr):sub(1, 300)
  end
end


-- [阶段491x ★] 弱引导（WeakGuide）：主界面按钮亮光高亮 + 提示音，指挥玩家点某功能。
--   数据源 = CData_WeakGuide（m_FormName / m_ButtonName / m_UseFx 特效），
--   表单基类每次刷新读 GetValue_ByFormName(formName)，满足 open 条件就给按钮
--   AddEffectToUI 加高亮 + 播 Play_UI_Hint_OnClick。
--   本地私服不下发引导存档 → 客户端每次判「没点过」→ 每局重亮。
--   关法：hook DocAgent/CData_WeakGuide 的取值方法返回**空 map**，表单拿不到配置就不加特效。
--
--   【坑 · 2026-10-21】初版写的是 `return nil`，直接把主界面打死：
--     UIBase.lua:857  CheckWeakGuide
--       local dict = CData_WeakGuide:GetValue_ByFormName(self:GetName())
--       if dict.Count == 0 then return end          ← 这里 nil 索引
--     → 每帧抛 LuaException → 客户端弹「发生未知错误」→ Form_MainCity 卡死进不去。
--   原版契约：CData_WeakGuide:_TryCacheByMainKey 的两个出口
--     「主键为 nil」→ return defaultMap（Count=0 的空 doc map）
--     「查到/查不到」→ return m_map[key] 或 GetNewMap(...)
--   **从不返回 nil**。桩函数必须还回同一个空 map（defaultMap），
--   这样弱引导照样不亮（Count==0 提前 return），但契约不破。
-- WeakGuide 也是官方新手教程的一部分，恢复原生按钮高亮与点击提示。
if not rawget(_G, "__WOR_ENABLE_TUTORIAL") then
  local okw, errw = pcall(function()
    local WG = nil
    local okm, m = pcall(require, "DocAgent/CData_WeakGuide")
    if okm and type(m) == "table" then WG = m end
    if WG == nil then
      local g = rawget(_G, "CData_WeakGuide")
      if type(g) == "table" then WG = g end
    end
    if type(WG) ~= "table" then return end
    -- 优先复用原版那个空 map（Count=0，本体空表，pairs 安全）；取不到才自己造。
    -- 注意 defaultMap 定义在父类 DocAgentBase 上，必须走 __index 链，不能用 rawget。
    local empty = nil
    pcall(function() empty = WG.defaultMap end)
    if type(empty) ~= "table" then empty = { Count = 0 } end
    if type(WG.GetValue_ByFormName) == "function"
       and rawget(_G, "__WOR_WG_GetValue_ByFormName") == nil then
      _G.__WOR_WG_GetValue_ByFormName = WG.GetValue_ByFormName
      WG.GetValue_ByFormName = function() return empty end
    end
    -- GetValue_ByFormNameAndButtonName 保持原版：它有 defaultElement 兜底，
    -- 本身永不返回 nil，且全库无调用点（只有定义）。
  end)
  _G.__WOR_WG_DONE = okw and true or tostring(errw)
end


-- [阶段493 ★★] 抽卡翻牌面板 Form_LotteryFlipCard.OnActive 抛异常
--
--   【症状】抽完卡弹出翻牌面板时 Flog 刷：
--     UIBase.DoActive , OnActive error:Form_LotteryFlipCard
--     Form_LotteryFlipCard.lua:319: attempt to compare number with nil
--     （in function 'IsDoubleFactionOrKing'）
--
--   【根因 · 客户端缺陷，不是服务端数据问题】
--     main/17 绑定格子时：
--        itemCfg = mtItemData():GetItemCfgById(m_ShowHeroList[i+1])   -- 值 = vReward.iID
--        self:IsDoubleFactionOrKing(itemCfg.m_ID)                     ← 传 itemId(20001)
--     main/18:
--        local cfg = CData_Unit:GetValue_ByID(k)   -- 却拿 itemId 去查 Unit 表
--        if cfg == nil then return false end
--        if ItemQuality.Purple <= cfg.m_Quality then ...
--     Unit 表主键是 heroId(2001)，Item 主键是 itemId(20001)，两个 id 空间不重叠
--     （实测 210/211 撞不上）→ GetValue_ByID 返回 defaultElement 占位对象
--     （非 nil，所以 nil 判据挡不住）→ 占位 m_Quality = nil → `2 <= nil` 抛。
--
--   【为什么服务端侧两种发法都不行】（已用真表量化）
--     · vReward.iID 发 itemId → 210/211 拿 itemId 查 Unit 失败 → 崩
--     · vReward.iID 发 baseId → GetItemCfgById 208/211 查不到 → m_ID=nil → 后面索引崩
--     所以只能在客户端补一层 nil 判据：查不到就当作「不是双阵营/国王卡」。
--
--   【补法】保留原逻辑，只在比较前确认 m_Quality 是 number。
do
  local okf, errf = pcall(function()
    local okm, F = pcall(require, "UI/Form_LotteryFlipCard")
    if not (okm and type(F) == "table") then return end
    if type(F.IsDoubleFactionOrKing) ~= "function" then return end
    if rawget(_G, "__WOR_FK_orig") ~= nil then return end
    _G.__WOR_FK_orig = F.IsDoubleFactionOrKing
    F.IsDoubleFactionOrKing = function(self, heroId)
      local cfg = nil
      pcall(function() cfg = CData_Unit:GetValue_ByID(heroId) end)
      if type(cfg) ~= "table" then return false end
      -- 占位对象（查不到）的 m_Quality 是 nil，这里直接放弃高亮，不抛
      if type(cfg.m_Quality) ~= "number" then return false end
      local PQ = ItemQuality and ItemQuality.Purple
      if type(PQ) ~= "number" then return false end
      if PQ <= cfg.m_Quality then
        -- 原版还看双阵营/国王配置，两者都没有就不算
        local king, member = nil, nil
        pcall(function() king = mtActivityData():ConvertFactionKing(cfg.m_FactionKing) end)
        pcall(function() member = mtActivityData():ConvertOnShowFactionMember(cfg.m_OnShowFactionMember) end)
        local nMember = 0
        if type(member) == "table" then nMember = #member end
        return (king or 0) ~= 0 or nMember >= 2
      end
      return false
    end
  end)
  _G.__WOR_FK_DONE = okf and true or tostring(errf)
end


-- [阶段485 ★★★] 修掉「阶段474 那版 SetEquipInfo 补丁」——它就是「仓库装备没图标」的根因
--
--   【症状】背包/仓库的装备格子只有边框、没有图标，但格子里能点、右侧详情
--           有图标有数值。Flog 每次绑定刷一条【CData_Item】主键不能为nil。
--
--   【阶段474 当年怎么想的】看到 EquipUIHelper.lua:71 「attempt to index a nil
--           value」就以为「配置查不到 → 下面一行索引 nil 崩」，于是写成
--           「查不到 cfg 就 return」——**跳过这一格**，把崩溃换成不画。
--
--   【为什么这是错的】（阶段485 实机逐项取证）
--     1. 原生 EquipUIHelper.SetEquipInfo（lua_dec.bin 模块 719 proto#1，
--        src=...EquipUIHelper.lua linedefined=29）拿到我们下发的数据是**跑得通的**：
--        把原生函数装回去、重绑一格，`cache:Image("c_Icon").sprite.name`
--        读到的是 **Item_100301** —— 真图标。补丁在的时候读到的是 **alpha**（空图）。
--     2. 那条 nil 主键不是「查不到」，是**补丁自己造出来的**：
--        真实调用点传参形状不止一种（有 (cache,equip,extra) 三元，
--        也有省略 cache 的），补丁只认 `equipData.iItemId`，
--        形状一变 itemId 就是 nil → `GetItemCfgById(nil)` → 刷日志 → return。
--        证据：补丁在时一次重绑 Flog 涨 245 条「主键不能为nil」；
--        换回原生（或本版归一参数）后一次重绑只涨 1 条。
--     3. 也就是说：**补丁把「渲染」整段跳过了**，格子当然空白；
--        而右侧详情走 `equip.vItemConfig` 缓存字段、不经过这条函数，所以正常。
--
--   【本版怎么改】只做两件事，**绝不再跳过原生渲染**：
--     ① 参数归一：不认位置，认类型——userdata 当 cache，
--        带 iItemId/iItemUid 的 table 当 equip（缺 iItemId 就用 iItemUid 反查），
--        其余 table 当 extraParam；
--     ② 原生调用整体包 pcall：真崩也不冒到 Unity 的 InfinityGrid，
--        只记在 __WOR_EQUIPINFO_ERR 里。
do
  local ok, err = pcall(function()
    local helper = require("UI/Common/EquipUIHelper")
    if type(helper) ~= "table" then return end
    if helper.__wor_s485 then return end
    local orig = helper.SetEquipInfo
    if type(orig) ~= "function" then return end

    helper.SetEquipInfo = function(...)
      local n = select("#", ...)
      local cache, equip, extra
      for i = 1, n do
        local a = select(i, ...)
        local t = type(a)
        if t == "userdata" then
          if cache == nil then cache = a end
        elseif t == "table" then
          if equip == nil and (a.iItemId ~= nil or a.iItemUid ~= nil) then
            equip = a
          elseif extra == nil then
            extra = a
          end
        end
      end
      -- 只拿到 iItemUid（没有 iItemId）时按 uid 反查真实装备对象
      if equip ~= nil and equip.iItemId == nil and equip.iItemUid ~= nil then
        pcall(function()
          local e2 = mtEquipData():GetEquipByUid(equip.iItemUid)
          if e2 ~= nil then equip = e2 end
        end)
      end
      if equip == nil then
        _G.__WOR_EQUIPINFO_SKIP = (_G.__WOR_EQUIPINFO_SKIP or 0) + 1
        return
      end
      local okr, er = pcall(orig, cache, equip, extra)
      if not okr then
        _G.__WOR_EQUIPINFO_ERR = tostring(er)
      end
    end
    helper.__wor_s485 = true
  end)
  _G.__WOR_EQUIPINFO_DONE = ok and true or tostring(err)
end


-- [阶段474b] 列表级兜底：Panel_BackpackEquipPanel._OnBindItem / _RefreshEquipItem
--   目的只有一个：一格画不出来不能让异常从 InfinityGrid.Update 冒出去把整个列表刷挂。
--   ★ 阶段485 修正：原来失败时 `return o`（返回 false），仿格子的调用方会把
--     「绑定成功」判成失败；这里改成失败不返回任何值，成功时仍返回原函数的返回值。
do
  local ok, err = pcall(function()
    local panel = require("UI/BackpackIntegration/Panel_BackpackEquipPanel")
    if type(panel) ~= "table" then return end
    local names = { "_OnBindItem", "_RefreshEquipItem" }
    for _, n in ipairs(names) do
      local orig = panel[n]
      if type(orig) == "function" and not panel["__wor_s485_" .. n] then
        panel["__wor_s485_" .. n] = true
        panel[n] = function(self, ...)
          local r = table.pack(pcall(orig, self, ...))
          if not r[1] then
            _G.__WOR_BACKPACK_ERR = tostring(r[2])
            return nil
          end
          return table.unpack(r, 2, r.n)
        end
      end
    end
    _G.__WOR_BACKPACK_PATCHED = true
  end)
  _G.__WOR_BACKPACK_DONE = ok and true or tostring(err)
end


do
  local ok, err = pcall(function()
    local st = mtStageData()
    local idx = getmetatable(st).__index
    local orig = idx.GetBattleHeroData
    if type(orig) ~= "function" then
      return
    end

    local function buildOne(hid)
      local hd = mtHeroData()
      local hidx = getmetatable(hd).__index
      local okc, ch = pcall(hidx.GetCharactorByUid, hd, hid)
      if not okc or type(ch) ~= "table" then
        return nil
      end
      return {
        iheroId = ch.iHeroId,
        iHeroId = ch.iHeroId,
        iBaseId = ch.iBaseId,
        iLevel = ch.iLevel or 1,
        iExp = ch.iExp or 0,
        iStarLevel = ch.iStarLevel or 1,
        iSublimLevel = ch.iSublimLevel or 0,
        iPower = ch.iPower or 0,
        iCost = ch.iCost or 0,
        iSkinId = ch.iSkinId or 0,
        uiHeroShapeId = ch.uiHeroShapeId or 0,
        iAwakeningFlag = ch.iAwakeningFlag or 0,
        bLike = ch.bLike or false,
        mSkillLevel = ch.mSkillLevel or {},
        vEquipSlot = ch.vEquipSlot or {},
        HeroUpData = { m_addLevel = 0, m_addExp = 0, m_BeginExp = 0 },
      }
    end

    -- 判断一个表是否"残缺"（缺 iBaseId）
    local function isIncomplete(t)
      if type(t) ~= "table" then
        return true
      end
      for _, v in pairs(t) do
        if type(v) == "table" then
          if v.iBaseId == nil then
            return true
          end
        end
      end
      return false
    end

    idx.GetBattleHeroData = function(self)
      if rawget(_G, "__WOR_ENABLE_TUTORIAL") then
        return orig(self)
      end
      local ok1, res = pcall(orig, self)

      -- 原生结果完整 -> 直接用
      if ok1 and type(res) == "table" then
        local c = 0
        for _ in pairs(res) do
          c = c + 1
        end
        if c > 0 and not isIncomplete(res) then
          return res
        end
      end

      -- 否则重建
      local out = {}
      local ok2, bd = pcall(self.GetBattleData, self)
      local hs = nil
      if ok2 and type(bd) == "table" then
        hs = bd.m_Heros
      end
      -- 原生残缺表里的 key 也是 heroId，可作为兜底来源
      if type(hs) ~= "table" and ok1 and type(res) == "table" then
        hs = {}
        for k in pairs(res) do
          hs[#hs + 1] = { iHeroId = k }
        end
      end
      if type(hs) ~= "table" then
        return out
      end

      for slot, uid in pairs(hs) do
        local hid = uid
        if type(uid) == "table" then
          hid = uid.iHeroId or uid.iheroId
        end
        if hid then
          local one = buildOne(hid)
          if one then
            out[hid] = one
          end
        end
      end
      return out
    end
  end)
  _G.__WOR_BHD_PATCHED = true
end


-- [阶段463e ★] 结算界面防崩溃
--   现象：10606 到了之后客户端抛
--     Form_BattleEnd.lua:1478 _SetHeroExp:
--     attempt to perform arithmetic on a nil value (field 'm_addLevel')
--   根因：结算界面遍历 mtStageData().m_FightingHero，读每一个元素的
--         HeroUpData.m_addLevel / m_addExp / m_BeginExp 做加法；
--         我们没下发经验加成结构，字段是 nil。
--   修法：给 m_FightingHero 的每个元素补默认 HeroUpData（只补缺，不覆盖），
--         并把 m_FightingHero 兜底成表（nil 也会炸）。
do
  pcall(function()
    local st = mtStageData()
    local idx = getmetatable(st).__index
    local DEFAULT_UP = { m_addLevel = 0, m_addExp = 0, m_BeginExp = 0 }

    local function normalize(t)
      if type(t) ~= "table" then
        return t
      end
      for k, v in pairs(t) do
        if type(v) == "table" then
          local up = rawget(v, "HeroUpData")
          if type(up) ~= "table" then
            up = {}
            v.HeroUpData = up
          end
          if up.m_addLevel == nil then up.m_addLevel = 0 end
          if up.m_addExp == nil then up.m_addExp = 0 end
          if up.m_BeginExp == nil then up.m_BeginExp = 0 end
        end
      end
      return t
    end
    _G.__WOR_NORMALIZE_UP = normalize

    -- ① 读 m_FightingHero 时保证是表，并就地补齐
    local mt = getmetatable(st)
    if mt and type(mt.__index) == "table" then
      local src = mt.__index
      -- 把 m_FightingHero 变成取值即补齐的属性（若有 __index 生效基础）
      local raw = rawget(st, "m_FightingHero")
      if type(raw) == "table" then
        normalize(raw)
      end
    end
    if type(rawget(st, "m_FightingHero")) == "table" then
      normalize(rawget(st, "m_FightingHero"))
    end

    -- ② 直接兜住 10606 处理函数：结算前后各补一次
    local function sweep()
      pcall(function()
        local fh = st.m_FightingHero
        if type(fh) == "table" then normalize(fh) end
      end)
      pcall(function()
        local bhd = idx.GetBattleHeroData and idx.GetBattleHeroData(st)
        if type(bhd) == "table" then normalize(bhd) end
      end)
      pcall(function()
        local ae = st.m_AddExpHero
        if type(ae) == "table" then normalize(ae) end
      end)
    end
    _G.__WOR_SWEEP_UP = sweep

    -- ③ 每次进 Update 都补一次（结算窗口只有几百毫秒，靠事件驱动不保险）
    local ups = idx.UpdateBySecond
    if type(ups) == "function" and not _G.__WOR_UP_HOOKED then
      _G.__WOR_UP_HOOKED = true
      idx.UpdateBySecond = function(self2, ...)
        local r = ups(self2, ...)
        pcall(sweep)
        return r
      end
    end

    -- ④ 关键：在 10606 的 handler **之前**跑 sweep
    --    10605 发出到收到 10606 只隔几十毫秒，等不到 UpdateBySecond。
    --    做法与阶段412 验证 10604 时一致：包一层 mEventCallback。
    if not _G.__WOR_10606_HOOKED then
      pcall(function()
        local nm = mtNetworkManager()
        local tbl = nm and nm.mNetworkEventCallTable
        if type(tbl) ~= "table" then return end
        local reg = tbl[10606]
        if type(reg) ~= "table" or type(reg.mEventCallback) ~= "function" then return end
        local orig = reg.mEventCallback
        reg.mEventCallback = function(self2, msg, code)
          pcall(sweep)
          return orig(self2, msg, code)
        end
        _G.__WOR_10606_HOOKED = true
      end)
    end

    sweep()
    _G.__WOR_UP_DONE = true
  end)
end


-- [阶段463f ★★] 真正的结算崩溃点：mtHeroData.GetCharactorByUid
--   Form_BattleEnd._SetHeroExp 的常量池（lua_dec.bin@0x1a5e085）是：
--     m_FightingHero -> mtStageData.GetStageCfg -> m_HeroExpUp -> m_ExpAddNum
--     -> CData_Unit.GetValue_ByID(iBaseId) -> mtHeroData.GetCharactorByUid(iheroId)
--     -> HeroUpData.m_addLevel / m_addExp
--   所以它读的是 **GetCharactorByUid 返回对象** 的 HeroUpData，而不是
--   GetBattleHeroData 的结果 —— 前一段补丁管不到这里，这就是仍然抛
--   "arithmetic on a nil value (field 'm_addLevel')" 的原因。
--   修法：包装 GetCharactorByUid，返回前把 HeroUpData 三件套补齐（只补缺）。
do
  pcall(function()
    local hd = mtHeroData()
    local hidx = getmetatable(hd).__index
    local orig = hidx.GetCharactorByUid
    if type(orig) ~= "function" or _G.__WOR_CBU_PATCHED then
      return
    end

    local function fixOne(ch)
      if type(ch) ~= "table" then
        return ch
      end
      local up = rawget(ch, "HeroUpData")
      if type(up) ~= "table" then
        up = {}
        ch.HeroUpData = up
      end
      if up.m_addLevel == nil then up.m_addLevel = 0 end
      if up.m_addExp == nil then up.m_addExp = 0 end
      if up.m_BeginExp == nil then up.m_BeginExp = 0 end
      return ch
    end

    hidx.GetCharactorByUid = function(self, uid)
      local ok, ch = pcall(orig, self, uid)
      if ok then
        return fixOne(ch)
      end
      return ch
    end
    _G.__WOR_CBU_PATCHED = true
  end)
end


-- [阶段463j ★★★] 真正的崩溃点收口
--   常量池 lua_dec.bin@0x2035a9 显示 _SetHeroExp 的完整数据流：
--     stageCfg = mtStageData:GetStageCfg(stageId)
--     heroData = mtHeroData:GetCharactorByUid(heroId)
--     exp      = heroData.HeroUpData.m_addLevel / m_addExp / m_BeginExp
--   上一段包装了 GetCharactorByUid，但 _SetHeroExp 拿到的 heroData 仍可能在
--   **战斗结束时已经被回收**（GetCharactorByUid 返回 nil 或纯数字），
--   于是 `heroData.HeroUpData.m_addLevel` 依然 nil。
--   这一段的修法：把 m_FightingHero 兜成**有内容的表**，让 _SetHeroExp 至少
--   能遍历到 2 个元素；同时给 mtHeroData 补一个「永远能返回带 HeroUpData 的」兜底。
do
  pcall(function()
    local st = mtStageData()
    local idx = getmetatable(st).__index
    local hd = mtHeroData()
    local hidx = getmetatable(hd).__index

    local function mkUp()
      return { m_addLevel = 0, m_addExp = 0, m_BeginExp = 0 }
    end

    -- ① 记录一场战斗里用过的 heroId（从 m_BattleData.m_Heros 抓）
    local function collectHeroIds()
      local ids = {}
      pcall(function()
        local bd = st.m_BattleData
        if type(bd) == "table" and type(bd.m_Heros) == "table" then
          for _, v in pairs(bd.m_Heros) do
            local hid = nil
            if type(v) == "table" then
              hid = v.iHeroId or v.iheroId or v.iID
            elseif type(v) == "number" then
              hid = v
            end
            if hid then ids[#ids + 1] = hid end
          end
        end
      end)
      if #ids == 0 and type(_G.__WOR_TEAM_IDS) == "table" then
        for i, h in ipairs(_G.__WOR_TEAM_IDS) do ids[i] = h end
      end
      return ids
    end

    -- ② 把 m_FightingHero 兜成表（nil 时按队伍造）
    --   ⚠️ [阶段463l 修正] 上一版用 rawset 往 m_FightingHero 塞**伪造英雄表**
    --   （{iheroId=..., HeroUpData={}}），这个字段是战斗结算/英雄列表共用的，
    --   塞进去之后英雄面板读到假对象 —— 头像、模型、星级全没了。
    --   现在：**只在原值是 table 时就地补 HeroUpData**；nil 就保持 nil。
    local function ensureFightingHero()
      local fh = rawget(st, "m_FightingHero")
      if type(fh) ~= "table" then
        return                          -- 不伪造，保持 nil
      end
      for _, v in pairs(fh) do
        if type(v) == "table" then
          local up = rawget(v, "HeroUpData")
          if type(up) ~= "table" then
            v.HeroUpData = mkUp()
          else
            if up.m_addLevel == nil then up.m_addLevel = 0 end
            if up.m_addExp == nil then up.m_addExp = 0 end
            if up.m_BeginExp == nil then up.m_BeginExp = 0 end
          end
        end
      end
    end
    _G.__WOR_ENSURE_FH = ensureFightingHero

    -- ③ GetCharactorByUid 兜底
    --   ⚠️ [阶段463l 修正] 上一版在这里**伪造英雄壳**（iBaseId=0 的假对象）返回给
    --   调用方，结果被英雄列表/头像面板读到 —— 角色头像和模型全部消失。
    --   现在改成：**只在真对象缺 HeroUpData 时补字段**，拿不到真对象就原样返回 nil，
    --   绝不返回假英雄。
    local origCBU = hidx.GetCharactorByUid
    if type(origCBU) == "function" and not _G.__WOR_CBU_HARDENED then
      _G.__WOR_CBU_HARDENED = true
      hidx.GetCharactorByUid = function(self, uid)
        local ok, ch = pcall(origCBU, self, uid)
        if ok and type(ch) == "table" then
          local up = rawget(ch, "HeroUpData")
          if type(up) ~= "table" then
            ch.HeroUpData = mkUp()
          else
            if up.m_addLevel == nil then up.m_addLevel = 0 end
            if up.m_addExp == nil then up.m_addExp = 0 end
            if up.m_BeginExp == nil then up.m_BeginExp = 0 end
          end
          return ch
        end
        return ch                      -- 保持原生行为（nil 就 nil）
      end
    end

    -- ④ Update 钩子里**不再写 m_FightingHero**，只补已有元素里缺的 HeroUpData
    local ups = idx.UpdateBySecond
    if type(ups) == "function" and not _G.__WOR_FH_HOOKED then
      _G.__WOR_FH_HOOKED = true
      idx.UpdateBySecond = function(self2, ...)
        local r = ups(self2, ...)
        pcall(ensureFightingHero)
        return r
      end
    end
    pcall(function()
      local nm = mtNetworkManager()
      local tbl = nm and nm.mNetworkEventCallTable
      local reg = tbl and tbl[10606]
      if type(reg) == "table" and type(reg.mEventCallback) == "function"
         and not _G.__WOR_10606_HOOKED2 then
        _G.__WOR_10606_HOOKED2 = true
        local o = reg.mEventCallback
        reg.mEventCallback = function(self2, msg, code)
          pcall(ensureFightingHero)
          return o(self2, msg, code)
        end
      end
    end)

    ensureFightingHero()
    _G.__WOR_FH_DONE = true
  end)
end


-- [阶段463k ★★★★] 最后一层：把 Form_BattleEnd 的结算流程整体护住
--   已确认的因果链（客户端 Flog + lua_dec 常量池）：
--     Handler_Stage_FinishChallenge_SC.HandleMessage
--       → EventCenter.Broadcast(CmdId_Stage_FinishChallenge_SC)
--       → Form_BattleEnd.OnNetworkEventResult            (Form_BattleEnd.lua:669)
--       → Form_BattleEnd._SetHeroExp                     (:1478)
--       → heroData.HeroUpData.m_addLevel   ← nil  → LuaException
--     OnNetworkEventResult 抛异常后**中断**，它后面负责退场的
--     BackToMainCity / InitPlayController / BattleEndPlay 全都没执行
--     → 界面永远停在战斗场景（这就是「无法正常结束战斗」的直接原因）。
--
--   既然最终数据源（GetCharactorByUid 在战斗结束后可能被回收）无法完全保证，
--   就用「保护性调用」：把 Form_BattleEnd 的 OnNetworkEventResult 包起来，
--   _SetHeroExp 失败时吞掉异常，让后续退场逻辑继续跑。
do
  pcall(function()
    if _G.__WOR_BE_GUARDED then
      return
    end
    local ui = nil
    pcall(function() ui = CS.ZGame.UI.UIManager end)
    -- Lua 侧 Form 是 require 出来的模块表，直接找已加载的
    local form = nil
    pcall(function()
      local ok, m = pcall(require, "UI/Form_BattleEnd")
      if ok and type(m) == "table" then form = m end
    end)
    if type(form) ~= "table" then
      return
    end

    local orig = form.OnNetworkEventResult
    if type(orig) ~= "function" then
      return
    end

    -- 单独护住 _SetHeroExp（它就是抛异常的那个）
    if type(form._SetHeroExp) == "function" and not _G.__WOR_SHE_GUARDED then
      _G.__WOR_SHE_GUARDED = true
      local oshe = form._SetHeroExp
      form._SetHeroExp = function(...)
        local ok = pcall(oshe, ...)
        if not ok and _G.__WOR_ENSURE_FH then
          pcall(_G.__WOR_ENSURE_FH)
          pcall(oshe, ...)      -- 补好数据再试一次
        end
        return true
      end
    end

    form.OnNetworkEventResult = function(self2, ...)
      -- 先把 m_FightingHero 铺满，再让原函数跑
      if _G.__WOR_ENSURE_FH then pcall(_G.__WOR_ENSURE_FH) end
      local ok, e = pcall(orig, self2, ...)
      if not ok then
        -- 原流程炸了：自己补一次退场
        pcall(function()
          if type(form.BackToMainCity) == "function" then
            form.BackToMainCity(self2)
          end
        end)
        _G.__WOR_BE_ERROR = tostring(e):sub(1, 200)
      end
      return true
    end
    _G.__WOR_BE_GUARDED = true
  end)
end


-- [阶段510 ★] 新档 N1-1 胜利对话/完成按钮被引导遮罩吞输入。
--   现场状态：battleend_1001001 的 NodeShowDialog(2) 仍 active，
--   Form_GuideDialog.m_InitOK=true 但 IsActive=false；与此同时
--   Form_GuideGlobalMask(order=3160) 压在 Form_GuideHoleMask(order=3040)
--   和 Form_BattleEnd(order=1040) 上方。GlobalMask 里还有 m_Image 与
--   EmptyRaycaster 两个 Graphic，都会让真实鼠标射线先命中遮罩。
--
--   不能直接 CloseCurGuide：后面还有官方的「点击完成并返回选关页」步骤。
--   这里在结算页更新循环里做极窄的一次性自检：对话连续隐藏 0.4 秒才重显，
--   避开正常关闭时的一帧过渡；并在该脚本活动时把 Dialog/HoleMask 放到
--   GlobalMask 上方、临时关闭 GlobalMask 内所有 Graphic 的 raycastTarget。
--   离开该脚本后恢复原始射线状态，不影响其他弱引导。
if rawget(_G, "__WOR_ENABLE_TUTORIAL") and not _G.__WOR_BE_DIALOG_WATCH then
  pcall(function()
    local form = require("UI/Form_BattleEnd")
    local origUpdate = form and form.OnUpdate
    if type(origUpdate) ~= "function" then return end

    local function getUICache()
      if type(ShowUI) ~= "function" or type(debug) ~= "table"
         or type(debug.getupvalue) ~= "function" then
        return nil
      end
      for i = 1, 30 do
        local name, value = debug.getupvalue(ShowUI, i)
        if name == nil then break end
        if name == "UIInstance" then return value end
      end
      return nil
    end

    local cache = getUICache()
    local dialogClass = require("UI/Form_GuideDialog")
    local globalClass = require("UI/Form_GuideGlobalMask")
    local holeClass = require("UI/Form_GuideHoleMask")
    local dialogId = dialogClass:GetID()
    local globalId = globalClass:GetID()
    local holeId = holeClass:GetID()
    local lastCheck = 0
    local originalGlobalRaycasts = {}

    local function getCachedForm(id)
      cache = cache or getUICache()
      return type(cache) == "table" and cache[id] or nil
    end

    local function isFormActive(value)
      local active = false
      if type(value) == "table" then
        pcall(function()
          local root = value.m_canvas and value.m_canvas.gameObject
            or value.m_csui and value.m_csui.gameObject
          active = root ~= nil and root.activeInHierarchy == true
        end)
      end
      return active
    end

    local function setGlobalRaycasts(global, enabled)
      if type(global) ~= "table" or global.m_canvas == nil then return end
      pcall(function()
        local graphics = global.m_canvas.gameObject:GetComponentsInChildren(
          typeof(CS.UnityEngine.UI.Graphic), true
        )
        for i = 0, graphics.Length - 1 do
          local graphic = graphics[i]
          if originalGlobalRaycasts[graphic] == nil then
            originalGlobalRaycasts[graphic] = graphic.raycastTarget == true
          end
          if enabled then
            graphic.raycastTarget = originalGlobalRaycasts[graphic] == true
          else
            graphic.raycastTarget = false
          end
        end
      end)
    end

    local function repairFirstVictoryGuideInput(script)
      local global = getCachedForm(globalId)
      if type(script) ~= "table" or script.m_ScriptName ~= "battleend_1001001" then
        setGlobalRaycasts(global, true)
        return
      end

      local hole = getCachedForm(holeId)
      local dialog = getCachedForm(dialogId)
      local globalActive = isFormActive(global)
      local holeActive = isFormActive(hole)
      local dialogActive = isFormActive(dialog)

      if globalActive then
        pcall(function() global.m_canvas.sortingOrder = 3000 end)
      end
      if holeActive then
        pcall(function() hole.m_canvas.sortingOrder = 3200 end)
      end
      if dialogActive then
        pcall(function() dialog.m_canvas.sortingOrder = 3240 end)
      end

      -- HoleMask 的目标就是结算页原生返回按钮；GlobalMask 的任何 Graphic
      -- 留着 raycastTarget 都会先于 BtnHitArea 命中，必须在原生引导面板接管时关闭。
      setGlobalRaycasts(global, not (holeActive or dialogActive))
    end

    local function repairHiddenFirstVictoryDialog()
      local now = CS.UnityEngine.Time.realtimeSinceStartup
      if type(now) ~= "number" or now - lastCheck < 0.25 then return end
      lastCheck = now

      local gg = mtGameGuide()
      local script = type(gg) == "table" and rawget(gg, "m_curScript") or nil
      repairFirstVictoryGuideInput(script)
      if type(script) ~= "table" or script.m_ScriptName ~= "battleend_1001001" then
        return
      end

      local node = nil
      for _, candidate in pairs(script.m_activeNodes or {}) do
        local cname = type(candidate) == "table" and type(candidate.class) == "table"
          and candidate.class.__cname or nil
        if cname == "NodeShowDialog" and tonumber(candidate.m_ID) == 2 then
          node = candidate
          break
        end
      end
      if type(node) ~= "table" or node.__worDialogReactivated then return end

      local dialog = getCachedForm(dialogId)
      local active = false
      if type(dialog) == "table" and dialog.m_csui ~= nil then
        pcall(function() active = dialog.m_csui.IsActive == true end)
      end
      if active then
        node.__worDialogHiddenSince = nil
        return
      end
      if type(dialog) ~= "table" or dialog.m_InitOK ~= true then return end

      local hiddenSince = tonumber(node.__worDialogHiddenSince)
      if hiddenSince == nil then
        node.__worDialogHiddenSince = now
        return
      end
      if now - hiddenSince < 0.4 then return end

      local data = node.m_sd
      if type(node.GetSD) == "function" then
        local ok, value = pcall(node.GetSD, node)
        if ok and type(value) == "table" then data = value end
      end
      if type(data) ~= "table" then return end

      local ok, shown = pcall(ShowUI, dialogId, data)
      if ok and shown ~= nil then
        node.__worDialogReactivated = true
        _G.__WOR_BE_DIALOG_REPAIRS = (_G.__WOR_BE_DIALOG_REPAIRS or 0) + 1
      else
        node.__worDialogHiddenSince = now
        _G.__WOR_BE_DIALOG_ERROR = tostring(shown):sub(1, 200)
      end
    end

    form.OnUpdate = function(self2, ...)
      origUpdate(self2, ...)
      pcall(repairHiddenFirstVictoryDialog)
    end
    _G.__WOR_BE_DIALOG_WATCH = true
  end)
end


-- [阶段510b ★] 首关结算完成按钮的真正锁和返回后的孤立遮罩。
--
-- 现场反汇编确认 Form_BattleEnd.OnBtnBackClicked 有两道前置锁：
--   GetWaitToCanButton() / m_InUploadAutoInfo。
-- 新档 N1-1 结算时客户端会进入 AutoUploading(7)，但离线服没有官方的
-- 自动战斗录像上传回调；同时 m_AutoTime=nil，_AutoBattleDataUpdate 也永远
-- 不会把它推进 AutoUploadFinish(9)。所以按钮、HoleMask 回调即使都正常，
-- 点击仍会被 OnBtnBackClicked 直接 return。
--
-- 此外，battleend_1001001 已结束并返回 Form_Dungeon 后，旧版 GameGuide
-- 会留下 m_curScript 和两个 GuideMask。CloseCurGuide 能清掉脚本；CloseUI
-- 再走 UIBase.Hide，把 m_csui.IsActive 关掉，避免全屏 GraphicRaycaster 继续
-- 吞掉选关页输入。所有处理都绑死首关脚本、检查点、目标路径与状态组合，
-- 不影响后续正常教程。
if rawget(_G, "__WOR_ENABLE_TUTORIAL") and not _G.__WOR_FIRST_VICTORY_EXIT_REPAIR then
  pcall(function()
    local battleClass = require("UI/Form_BattleEnd")
    local dungeonClass = require("UI/Form_Dungeon")
    local holeClass = require("UI/Form_GuideHoleMask")
    local globalClass = require("UI/Form_GuideGlobalMask")
    local origBattleUpdate = battleClass and battleClass.OnUpdate
    local origDungeonUpdate = dungeonClass and dungeonClass.OnUpdate
    if type(origBattleUpdate) ~= "function" or type(origDungeonUpdate) ~= "function" then
      return
    end

    local EXPECTED_SCRIPT = "battleend_1001001"
    local EXPECTED_CHECKPOINT = "点击返回选关按钮"
    local EXPECTED_PATH = "m_BattleResultContent/m_ButtonCount/Content/m_BtnContents1/m_BtnBack/Button_Special_3(Clone)"

    local function getUICache()
      if type(ShowUI) ~= "function" or type(debug) ~= "table"
         or type(debug.getupvalue) ~= "function" then
        return nil
      end
      for i = 1, 30 do
        local name, value = debug.getupvalue(ShowUI, i)
        if name == nil then break end
        if name == "UIInstance" then return value end
      end
      return nil
    end

    local cache = getUICache()
    local guideMaskRaycasters = {}
    local orphanMaskSince = nil
    local orphanMaskCleaned = false
    local firstVictoryScriptSeen = false
    local n12StageSelectScript = nil
    local n12StageSelectSince = nil
    local n12StageSelectReplayed = setmetatable({}, {__mode = "k"})
    local function getCachedForm(id)
      cache = cache or getUICache()
      return type(cache) == "table" and cache[id] or nil
    end

    local function isLogicActive(form)
      local active = false
      if type(form) == "table" then
        pcall(function() active = form.m_csui.IsActive == true end)
      end
      return active
    end

    -- UIBase.Hide 只会把 m_csui.IsActive 置 false；这个旧客户端并不会关闭
    -- GuideMask 的 Unity 根节点，GraphicRaycaster 因此仍会覆盖整个屏幕。
    -- 让射线状态严格跟随逻辑活动状态，后续正常教程 ShowUI 后会自动恢复。
    local function syncGuideMaskRaycaster(form)
      if type(form) ~= "table" or form.m_canvas == nil then return end
      local shouldEnable = isLogicActive(form)
      pcall(function()
        local raycasters = form.m_canvas.gameObject:GetComponentsInChildren(
          typeof(CS.UnityEngine.UI.GraphicRaycaster), true
        )
        for i = 0, raycasters.Length - 1 do
          local raycaster = raycasters[i]
          local saved = guideMaskRaycasters[raycaster]
          if shouldEnable then
            if saved ~= nil then
              raycaster.enabled = saved
              guideMaskRaycasters[raycaster] = nil
            end
          else
            if saved == nil then
              guideMaskRaycasters[raycaster] = raycaster.enabled == true
            end
            raycaster.enabled = false
          end
        end
      end)
    end

    local function syncGuideMaskInput()
      syncGuideMaskRaycaster(getCachedForm(holeClass:GetID()))
      syncGuideMaskRaycaster(getCachedForm(globalClass:GetID()))
    end

    local function currentFirstVictoryScript()
      local gg = mtGameGuide()
      local script = type(gg) == "table" and rawget(gg, "m_curScript") or nil
      if type(script) == "table" and script.m_ScriptName == EXPECTED_SCRIPT then
        firstVictoryScriptSeen = true
        return gg, script
      end
      return gg, nil
    end

    local function isExpectedHoleData(data)
      return type(data) == "table"
        and data.m_checkpoint == EXPECTED_CHECKPOINT
        and data.m_Path == EXPECTED_PATH
    end

    local function repairFirstVictoryExit(battle)
      local _, script = currentFirstVictoryScript()
      if type(script) ~= "table" or type(battle) ~= "table"
         or tonumber(battle.m_StageId) ~= 1001001 then
        return
      end

      local hole = getCachedForm(holeClass:GetID())
      local data = type(hole) == "table" and rawget(hole, "m_GuideData") or nil
      if not isExpectedHoleData(data) then return end

      -- 第一次 ShowUI 可能早于目标按钮完成布局。Display 重放会重新取目标、
      -- 重新打开 RectangleMask，且保留原生 m_Callback。
      local rectangleActive = false
      pcall(function()
        rectangleActive = hole.m_RectangleMask.gameObject.activeInHierarchy == true
      end)
      if not rectangleActive and hole.__worFirstVictoryDisplayData ~= data
         and type(hole.Display) == "function" then
        local targetActive = false
        pcall(function()
          targetActive = data.m_Target ~= nil
            and data.m_Target.gameObject.activeInHierarchy == true
        end)
        if targetActive then
          local ok = pcall(hole.Display, hole, data)
          if ok then
            hole.__worFirstVictoryDisplayData = data
            _G.__WOR_FIRST_VICTORY_DISPLAY_REPAIRS =
              (_G.__WOR_FIRST_VICTORY_DISPLAY_REPAIRS or 0) + 1
          end
        end
      end

      local enum = rawget(_G, "AutoBattleStatusType")
      local uploading, finished = 7, 9
      pcall(function()
        uploading = enum.AutoUploading
        finished = enum.AutoUploadFinish
      end)
      if battle.m_UpLoadAutoBattleAnimStarus == uploading
         and battle.m_InUploadAutoInfo == true
         and battle.m_AutoTime == nil
         and type(battle._SetAutoBattleStatus) == "function" then
        battle.m_UpLoadAutoBattleAnimStarus = finished
        local ok = pcall(battle._SetAutoBattleStatus, battle)
        if ok and battle.m_InUploadAutoInfo ~= true then
          _G.__WOR_FIRST_VICTORY_UPLOAD_REPAIRS =
            (_G.__WOR_FIRST_VICTORY_UPLOAD_REPAIRS or 0) + 1
        end
      end
    end

    local function cleanupFinishedFirstVictoryGuide()
      local gg, script = currentFirstVictoryScript()
      if type(gg) ~= "table" or type(script) ~= "table" then return end

      local ended, running = false, true
      if type(script.IsEnd) == "function" then
        local ok, value = pcall(script.IsEnd, script)
        ended = ok and value == true
      end
      if type(script.IsRunning) == "function" then
        local ok, value = pcall(script.IsRunning, script)
        running = not ok or value == true
      end
      if not ended or running then return end

      local dungeon = getCachedForm(dungeonClass:GetID())
      local battle = getCachedForm(battleClass:GetID())
      local hole = getCachedForm(holeClass:GetID())
      local data = type(hole) == "table" and rawget(hole, "m_GuideData") or nil
      if not isLogicActive(dungeon) or isLogicActive(battle)
         or type(data) == "table" then
        return
      end

      if type(gg.CloseCurGuide) == "function" then
        pcall(gg.CloseCurGuide, gg)
      end
      -- 该客户端的 Shutdown/CloseGlobalMask 只保证脚本状态收口；再显式
      -- Hide 两个无数据窗体，确保 m_csui.IsActive=false、射线不再参与输入。
      if type(CloseUI) == "function" then
        pcall(CloseUI, holeClass:GetID())
        pcall(CloseUI, globalClass:GetID())
      end
      _G.__WOR_FIRST_VICTORY_CLEANUPS =
        (_G.__WOR_FIRST_VICTORY_CLEANUPS or 0) + 1
    end

    -- 有些旧存档已经把首关脚本从 GameGuide 中移除，但两个遮罩窗体仍保持
    -- 活动。这种状态无法再由上面的首关脚本分支收口，并会吞掉选关页的全部
    -- 点击。等待正常页面稳定 0.55 秒再清理，避开原生教程切换脚本的一帧空窗。
    local function cleanupOrphanGuideMasks()
      local gg = mtGameGuide()
      local script = type(gg) == "table" and rawget(gg, "m_curScript") or nil
      if type(script) == "table" then
        orphanMaskSince = nil
        orphanMaskCleaned = false
        return
      end

      -- 只收口本次运行中真正见过的 N1-1 结算脚本残留。后续原生
      -- 引导在脚本切换时会短暂出现 m_curScript=nil，不能仅凭这一点
      -- 就判定为孤立遮罩。
      if not firstVictoryScriptSeen then
        orphanMaskSince = nil
        return
      end

      local dungeon = getCachedForm(dungeonClass:GetID())
      local battle = getCachedForm(battleClass:GetID())
      if not isLogicActive(dungeon) or isLogicActive(battle) then
        orphanMaskSince = nil
        return
      end

      local hole = getCachedForm(holeClass:GetID())
      local global = getCachedForm(globalClass:GetID())
      local holeData = type(hole) == "table" and rawget(hole, "m_GuideData") or nil
      if type(holeData) == "table" then
        orphanMaskSince = nil
        return
      end
      local maskActive = isLogicActive(hole) or isLogicActive(global)
      pcall(function()
        maskActive = maskActive
          or (hole ~= nil and hole.m_canvas ~= nil
              and hole.m_canvas.gameObject.activeInHierarchy == true)
          or (global ~= nil and global.m_canvas ~= nil
              and global.m_canvas.gameObject.activeInHierarchy == true)
      end)
      if not maskActive then
        orphanMaskSince = nil
        orphanMaskCleaned = false
        return
      end
      if orphanMaskCleaned then return end

      local now = CS.UnityEngine.Time.realtimeSinceStartup
      if orphanMaskSince == nil then
        orphanMaskSince = now
        return
      end
      if now - orphanMaskSince < 0.55 then return end

      if type(CloseUI) == "function" then
        pcall(CloseUI, holeClass:GetID())
        pcall(CloseUI, globalClass:GetID())
      end
      -- CloseUI 在这个客户端只更新逻辑活动位，Unity 根节点可能仍开着；
      -- 立即同步射线状态，确保同一帧就把输入还给下层页面。
      pcall(syncGuideMaskInput)
      orphanMaskCleaned = true
      firstVictoryScriptSeen = false
      _G.__WOR_ORPHAN_GUIDE_MASK_CLEANUPS =
        (_G.__WOR_ORPHAN_GUIDE_MASK_CLEANUPS or 0) + 1
    end

    -- battleend_1001002 从结算页切回选关页时，应先进入事件 16 的
    -- NodeListenEvent，再由 Form_Dungeon.OnActive 广播
    -- Guide_StageSelectOnActive，随后显示指向 N1-3 的原生 HoleMask。
    -- 离线链路偶尔会在 Dungeon 已广播之后才收到引导存档并启动脚本，
    -- 导致脚本永久停在节点 8。这里只在该唯一状态稳定出现后重播一次
    -- 原生事件，不代替点击，也不推进其它引导节点。
    local function replayMissedN12StageSelect()
      local gg = mtGameGuide()
      local script = type(gg) == "table" and rawget(gg, "m_curScript") or nil
      if type(script) ~= "table"
         or script.m_ScriptName ~= "battleend_1001002"
         or n12StageSelectReplayed[script] then
        n12StageSelectScript = nil
        n12StageSelectSince = nil
        return
      end

      local waiting = nil
      local activeCount = 0
      for _, node in pairs(script.m_activeNodes or {}) do
        activeCount = activeCount + 1
        local sd = type(node) == "table" and rawget(node, "m_sd") or nil
        if type(node) == "table"
           and type(node.class) == "table"
           and node.class.__cname == "NodeListenEvent"
           and tonumber(node.m_ID) == 8
           and type(sd) == "table"
           and tonumber(sd.m_eventName) == 16 then
          waiting = node
        end
      end
      if activeCount ~= 1 or type(waiting) ~= "table" then
        n12StageSelectScript = nil
        n12StageSelectSince = nil
        return
      end

      local dungeon = getCachedForm(dungeonClass:GetID())
      local battle = getCachedForm(battleClass:GetID())
      if not isLogicActive(dungeon) or isLogicActive(battle)
         or dungeon.m_ActiveFinish ~= true then
        n12StageSelectScript = nil
        n12StageSelectSince = nil
        return
      end

      local now = CS.UnityEngine.Time.realtimeSinceStartup
      if type(now) ~= "number" then return end
      if n12StageSelectScript ~= script then
        n12StageSelectScript = script
        n12StageSelectSince = now
        return
      end
      if type(n12StageSelectSince) ~= "number"
         or now - n12StageSelectSince < 0.2 then
        return
      end

      local eventId = type(EventDefine) == "table"
        and EventDefine.Guide_StageSelectOnActive or nil
      if type(EventCenter) ~= "table"
         or type(EventCenter.Broadcast) ~= "function"
         or eventId == nil then
        return
      end

      n12StageSelectReplayed[script] = true
      local ok, err = pcall(EventCenter.Broadcast, EventCenter, eventId)
      if ok then
        _G.__WOR_N12_STAGE_SELECT_REPLAYS =
          (_G.__WOR_N12_STAGE_SELECT_REPLAYS or 0) + 1
      else
        n12StageSelectReplayed[script] = nil
        _G.__WOR_N12_STAGE_SELECT_REPLAY_ERROR = tostring(err):sub(1, 240)
      end
    end

    battleClass.OnUpdate = function(self2, ...)
      pcall(repairFirstVictoryExit, self2)
      return origBattleUpdate(self2, ...)
    end
    dungeonClass.OnUpdate = function(self2, ...)
      local results = {origDungeonUpdate(self2, ...)}
      pcall(replayMissedN12StageSelect)
      -- Do not close battleend_1001001 here.  The native script reports its
      -- result-page node as ended while it is handing off to event 16, then
      -- continues by forcing N1-2 selection and the N1-2 battle button.
      -- Treating that handoff as an orphan made the Back-to-Camp action live.
      -- Native guide nodes own both masks and release them at the correct end.
      pcall(syncGuideMaskInput)
      return table.unpack(results)
    end
    _G.__WOR_ORPHAN_GUIDE_MASK_REPAIR = true
    _G.__WOR_FIRST_VICTORY_EXIT_REPAIR = true
  end)
end


-- [阶段510c ★] 通用修复原生教程 HoleMask 的首帧布局竞态。
--
-- 首关结算并不是唯一受影响的位置。实机继续推进后，官方的
-- Singleton_EquipmentPlan_112 已经正常启动，NodeHoleMask(9) 也找到了
-- c_AddBg，但 Form_GuideHoleMask 仍是「默认全屏遮罩开、矩形/圆形孔全关」。
-- 这是 ShowUI/Display 早于目标控件完成布局造成的；同一份 m_GuideData 在布局
-- 稳定后重放 Display 会正确生成孔，并保留原生点击回调。
--
-- 这里挂在 HoleMask 自己的 OnUpdate 上，因此不依赖某个战役/主城窗体存活。
-- 只处理：逻辑活动、有遮罩、非全屏、目标已经激活、两种孔都没生成的情况；
-- 每份数据等待 0.35 秒后最多重放 3 次，避免正常过渡帧和坏数据形成刷新循环。
if rawget(_G, "__WOR_ENABLE_TUTORIAL") and not _G.__WOR_GUIDE_HOLE_LAYOUT_REPAIR then
  pcall(function()
    local holeClass = require("UI/Form_GuideHoleMask")
    local origUpdate = holeClass and holeClass.OnUpdate
    if type(origUpdate) ~= "function" then return end

    local states = setmetatable({}, {__mode = "k"})

    local function isActiveObject(value)
      local active = false
      if value == nil then return false end
      pcall(function()
        local go = value.gameObject or value
        active = go ~= nil and go.activeInHierarchy == true
      end)
      return active
    end

    local function hasActiveHole(form)
      for _, key in ipairs({
        "m_RectangleMask", "m_CircleMask",
        "m_RectangleHole", "m_CircleHole",
      }) do
        local value = rawget(form, key)
        if isActiveObject(value) then return true end
      end
      return false
    end

    local function repairMissingHole(form)
      if type(form) ~= "table" or form.m_csui == nil then return end
      local logicActive = false
      pcall(function() logicActive = form.m_csui.IsActive == true end)
      if not logicActive then return end

      local data = rawget(form, "m_GuideData")
      if type(data) ~= "table"
         or data.m_HasMask ~= true
         or data.m_IsFullMask == true
         or data.m_Target == nil
         or hasActiveHole(form)
         or not isActiveObject(data.m_Target) then
        return
      end

      local now = CS.UnityEngine.Time.realtimeSinceStartup
      if type(now) ~= "number" then return end
      local state = states[data]
      if state == nil then
        state = { firstSeen = now, lastTry = -1, attempts = 0 }
        states[data] = state
        return
      end
      if state.attempts >= 3 or now - state.firstSeen < 0.35
         or now - state.lastTry < 0.45 then
        return
      end

      state.attempts = state.attempts + 1
      state.lastTry = now
      local ok, err = pcall(form.Display, form, data)
      if ok then
        _G.__WOR_GUIDE_HOLE_LAYOUT_REPAIRS =
          (_G.__WOR_GUIDE_HOLE_LAYOUT_REPAIRS or 0) + 1
      else
        _G.__WOR_GUIDE_HOLE_LAYOUT_ERROR = tostring(err):sub(1, 240)
      end
    end

    holeClass.OnUpdate = function(self2, ...)
      local results = {origUpdate(self2, ...)}
      pcall(repairMissingHole, self2)
      return table.unpack(results)
    end
    _G.__WOR_GUIDE_HOLE_LAYOUT_REPAIR = true
  end)
end


-- [阶段463m ★★★★★] 结算经验条的数据源收口
--   现象（本轮最新实机日志）：
--     BattleEnd_ShowHeroExp.lua:103: attempt to compare number with nil
--   与该模块的常量池（lua_dec.bin@0x256b18c）对得上：
--     m_AddExpHero -> ipairs -> m_FightingHero -> HeroUpData
--       -> m_addLevel / m_addExp / m_Index / m_LastPlayNum
--       -> m_UpNum / m_UpEndTime / m_MaxLevel / m_BeginExp
--       -> m_StartExp / m_EndExp / m_EndLevel
--   但**数据源头是 mtHeroData:GetBattleWinHeroExp(stageId, heroId, ...)**
--   （常量池 0x20385f：GetCharactorByUid 之后的 GetBattleWinHeroExp，
--     返回表里取 iStarLevel/iLevel/iExp/m_addLevel/m_addExp/m_BeginExp）。
--   我们从来没实现这条经验计算，返回表是空的 → 后续做 number < nil 比较就抛。
--   这一段：包一层 GetBattleWinHeroExp，把缺的数值字段全部补 0，
--   保证结算面板能走完（数值是 0 经验，不涨级，但不会崩）。
do
  pcall(function()
    local hd = mtHeroData()
    local hidx = getmetatable(hd).__index
    local FIELDS = {
      "m_addLevel", "m_addExp", "m_BeginExp",
      "m_Index", "m_LastPlayNum", "m_UpNum", "m_UpEndTime",
      "m_MaxLevel", "m_StartExp", "m_EndExp", "m_EndLevel",
      "m_StartPlay", "m_NowTime",
      "iLevel", "iExp", "iStarLevel", "iBaseId", "iHeroId",
    }
    local function fill(t)
      if type(t) ~= "table" then
        t = {}
      end
      for _, k in ipairs(FIELDS) do
        if type(t[k]) ~= "number" then
          t[k] = 0
        end
      end
      t.m_addLevel = t.m_addLevel or 0
      t.m_addExp = t.m_addExp or 0
      t.m_BeginExp = t.m_BeginExp or 0
      local up = rawget(t, "HeroUpData")
      if type(up) ~= "table" then
        up = {}
        t.HeroUpData = up
      end
      if type(up.m_addLevel) ~= "number" then up.m_addLevel = 0 end
      if type(up.m_addExp) ~= "number" then up.m_addExp = 0 end
      if type(up.m_BeginExp) ~= "number" then up.m_BeginExp = 0 end
      return t
    end

    for _, name in ipairs({"GetBattleWinHeroExp", "GetBattleWinHeroExpByHeroId"}) do
      local orig = hidx[name]
      local flag = "__WOR_" .. name .. "_PATCHED"
      if type(orig) == "function" and not _G[flag] then
        _G[flag] = true
        hidx[name] = function(...)
          local ok, res = pcall(orig, ...)
          if ok then
            return fill(res)
          end
          return fill(nil)
        end
      end
    end

    -- 注意：**不动 m_AddExpHero**。
    --   它是 _SetHeroExp 在结算时自己用 table.insert 填出来的数组
    --   （常量池 0x256b18c：m_AddExpHero -> ipairs -> m_FightingHero -> HeroUpData），
    --   提前塞空表反而会干扰真实填充。
    _G.__WOR_EXP_DONE = true
  end)
end

-- ============================================================
-- 阶段485c：商店面板打开后空白 —— 客户端显示过滤补丁
--
-- 根因链（2026-10-21 全程实测，见 _docs/阶段485b_商店面板打不开.md）：
--   1. 商店类型列表 = ShopData:GetShopTypeDataList()，只收
--      `IsOpen==true and IsShow==true and k~=ShopType.GPReward` 的条目。
--   2. `IsShow` 由 _CheckShopTypeIsShow() 给出，而它**只对 ShopType.Skin 返回 true**
--      （实测 190/200/210/220/230/270/300 全部返回 false）。
--   3. `IsOpen` 由 _RefreshShopType 在 IsShow 为真时才落到 v 上；
--      普通商店 IsShow 恒 false → IsOpen 也没被设置（_InitShopData 也不设）。
--   4. shelf 级的 IsShow 由 IsShopShelfShow() 判（静态商店），
--      实测也为 nil，导致 _RefreshShopType 里 `if shelf.IsShow` 不成立、
--      ShopShelfList 拼不出来。
--
-- 结论：客户端这一版的 GetShopTypeDataList 只服务「皮肤商店」，普通商店在官方服
--   大概率走另一套（Form_UnityShop）。我们走 Form_Shop 这条路，只能打补丁。
--
-- 补丁内容（**只补显示开关，不动任何商品/价格/货架数据**）：
--   ① patch ShopData:_CheckShopTypeIsShow → 恒 (true, true, 未来 EndTime)
--   ② patch ShopData:RefreshAllShop → 跑完后给每个 type 补 IsOpen/IsShow，
--      并为每个 shelf 补 IsShow=true，让 ShopShelfList 建起来
--   ③ 让 GetShopTypeDataList 每次返回前兜底重建（不依赖调用顺序）
do
  pcall(function()
    local sd = mtShopData()
    local idx = getmetatable(sd).__index
    if type(idx) ~= "table" then return end

    -- 静态商店沿用旧补丁；另外开放服务端已经做过奖励可用性筛选的礼包族。
    -- 礼包货架不能直接信任客户端静态 ProductList：这份旧客户端还保留了
    -- 若干测试商品，因此下方会从 ProductMap 重建并显式剔除不可用商品。
    local STATIC_TYPE = {
      [190] = true, [200] = true, [210] = true, [220] = true,
      [230] = true, [270] = true, [300] = true, [400] = true,
      [170] = true,
    }
    local GIFT_TYPE = {
      [10] = true, [90] = true, [150] = true, [180] = true, [240] = true, [940] = true,
    }
    local SKIN_TYPE = { [170] = true }
    local GIFT_SHELF = {
      [199] = true, [1599] = true, [1899] = true,
      [2499] = true, [9401] = true,
    }

    local function isForcedType(typeId)
      typeId = tonumber(typeId)
      return STATIC_TYPE[typeId] or GIFT_TYPE[typeId]
    end

    local function rebuildGiftProducts(shelf)
      local productMap = type(shelf) == "table" and
                         rawget(shelf, "ProductMap") or nil
      if type(productMap) ~= "table" then return {} end
      local repair = rawget(_G, '__WOR_MALL_REPAIR')
      if repair then return repair.rebuildShelf(shelf) end
      local products = {}
      for productId, product in pairs(productMap) do
        productId = tonumber(productId)
        if productId and
           type(product) == "table" and product.IsOpen ~= false then
          products[#products + 1] = product
        end
      end
      table.sort(products, function(a, b)
        local ai = tonumber(a.Index) or tonumber(a.ProductIndex) or tonumber(a.Id) or 0
        local bi = tonumber(b.Index) or tonumber(b.ProductIndex) or tonumber(b.Id) or 0
        if ai == bi then
          return (tonumber(a.Id) or 0) < (tonumber(b.Id) or 0)
        end
        return ai < bi
      end)
      shelf.ProductList = products
      return products
    end

    -- ① _CheckShopTypeIsShow 恒真
    if type(idx._CheckShopTypeIsShow) == "function"
       and not _G.__WOR_SHOP_SHOW_PATCHED then
      _G.__WOR_SHOP_SHOW_PATCHED = true
      local origCheckShopTypeIsShow = idx._CheckShopTypeIsShow
      idx._CheckShopTypeIsShow = function(self, shopTypeId)
        if STATIC_TYPE[tonumber(shopTypeId)] then
          return true, true, os.time() + 86400 * 365
        end
        return origCheckShopTypeIsShow(self, shopTypeId)
      end
    end

    -- ② 补 type / shelf 的显示开关
    local function heal()
      local map = rawget(sd, "m_ShopDataMap")
      if type(map) ~= "table" then return end
      local now = os.time()
      for tid, v in pairs(map) do
        if isForcedType(tid) and type(v) == "table" then
          if GIFT_TYPE[tonumber(tid)] then
            v.IsOpen = true
            v.CheckResource = false
          elseif v.IsOpen == nil then
            v.IsOpen = true
          end
          if GIFT_TYPE[tonumber(tid)] then
            -- Zero is the native no-countdown sentinel, not an invented year.
            v.EndTime = 0
          elseif v.EndTime == nil or (type(v.EndTime) == "number" and v.EndTime < now) then
            v.EndTime = now + 86400 * 365
          end
          local shelfMap = rawget(v, "ShopShelfMapWithIdType")
          if type(shelfMap) == "table" then
            local lst = {}
            for _, m in pairs(shelfMap) do
              if type(m) == "table" then
                for sid, shelf in pairs(m) do
                  if type(shelf) == "table" then
                    if GIFT_TYPE[tonumber(tid)] then
                      if GIFT_SHELF[tonumber(sid)] or tonumber(tid) == 90 then
                        shelf.IsShow = #rebuildGiftProducts(shelf) > 0
                        local repair = rawget(_G, '__WOR_MALL_REPAIR')
                        if shelf.IsShow and repair then
                          shelf.CheckResource = repair.checkResources(shelf)
                          if shelf.CheckResource then v.CheckResource = true end
                        end
                      else
                        shelf.IsShow = false
                      end
                    elseif SKIN_TYPE[tonumber(tid)] then
                      -- SkinStore has a native panel, but some cached activity cards cannot be granted locally.
                      shelf.IsShow = #rebuildGiftProducts(shelf) > 0
                    elseif shelf.IsShow == nil then
                      shelf.IsShow = true
                    end
                    if shelf.IsShow then lst[#lst + 1] = shelf end
                  end
                end
              end
            end
            if GIFT_TYPE[tonumber(tid)] then
              local repair = rawget(_G, '__WOR_MALL_REPAIR')
              if repair and repair.nativeOfferShelves then
                lst = repair.nativeOfferShelves(sd, v, lst)
              end
              v.ShopShelfList = lst
              v.IsShow = #lst > 0
            elseif #lst > 0 then
              v.ShopShelfList = lst
              v.IsShow = true
            end
          end
        end
      end
      rawset(sd, "m_ShopDataList", nil)
    end

    -- ②a. RefreshAllShop 之后自愈
    if type(idx.RefreshAllShop) == "function" then
      local orig = idx.RefreshAllShop
      idx.RefreshAllShop = function(self, ...)
        local ok, res = pcall(orig, self, ...)
        heal()
        return res
      end
    end

    -- ③ GetShopTypeDataList 返回前兜底重建
    if type(idx.GetShopTypeDataList) == "function" then
      local orig = idx.GetShopTypeDataList
      idx.GetShopTypeDataList = function(self, ...)
        heal()
        local original = orig(self, ...)
        local map = rawget(self, "m_ShopDataMap")
        if type(map) ~= "table" then return original end

        local byType, extras = {}, {}
        if type(original) == "table" then
          for _, value in ipairs(original) do
            local typeId = tonumber(type(value) == "table" and value.ShopTypeId)
            if typeId and not byType[typeId] then byType[typeId] = value end
          end
        end
        for typeId, value in pairs(map) do
          typeId = tonumber(typeId)
          if isForcedType(typeId) and type(value) == "table" and
             value.IsOpen and value.IsShow and
             type(value.ShopShelfList) == "table" and
             #value.ShopShelfList > 0 then
            byType[typeId] = value
          elseif type(value) == "table" and value.IsOpen and value.IsShow and
                 type(value.ShopShelfList) == "table" and
                 #value.ShopShelfList > 0 and not byType[typeId] then
            extras[#extras + 1] = value
          end
        end

        -- 保持推荐礼包在首位，把新增礼包集中放在其后；卡类和钻石商店仍按
        -- 用户熟悉的顺序保留。其余客户端原生类型最后按配置顺序追加。
        local order = {80, 10, 30, 150, 170, 180, 240, 940, 50, 70, 40}
        local out, used = {}, {}
        for _, typeId in ipairs(order) do
          if byType[typeId] then
            out[#out + 1] = byType[typeId]
            used[typeId] = true
          end
        end
        for typeId, value in pairs(byType) do
          if not used[typeId] then extras[#extras + 1] = value end
        end
        table.sort(extras, function(a, b)
          return (tonumber(a.ShopTypeOrder) or tonumber(a.ShopTypeId) or 0) <
                 (tonumber(b.ShopTypeOrder) or tonumber(b.ShopTypeId) or 0)
        end)
        for _, value in ipairs(extras) do out[#out + 1] = value end
        rawset(self, "m_ShopDataList", out)
        return out
      end
    end

    _G.__WOR_SHOP_UI_PATCHED = true
  end)
end

-- ============================================================
-- 阶段485d：商店内容区空白 —— 面板分派兜底（客户端侧保险）
--
-- 【官方分派规则（UI/Form_Shop#main/24 反汇编，静态分派表）】
--   `_CreateShopShelf(self, shelf, shelfId, idType)` 只在四个 ShopType 上出面板：
--       Gift(30) → Panel_ShopDailyVaue / Panel_ShopShelf_Gift
--       Common(40) → Panel_ShopShelf_Common          ← 我们要的
--       Christmas(90) / OpenServicePackage(80) / WCoin(160) / Skin(170)
--       + 若干 shelfId 特判（Privilege 702 / MonthlyCard 501~599 / FirstCharge 1101）
--   **链尾没有 else**：0554 `RETURN A=0 B=1`（0 个返回值 = nil）。
--   所以货架 ShopTypeId 落在 190/200/210/220/230/270/300（客户端 CData_Shelf 里
--   的活动/Awakening/PVP/Union 类型）时，Form_Shop 根本不需要它们 →
--   `_InitShopShelf` 把 nil 存进 m_PanelContents → 中间内容区空白。
--
-- 【服务端已改主路】
--   server/shop_activity.py 的 `_type_of_shelf` 现在把所有货架归到 Common(40)，
--   正常情况走官方 0060 分支，根本不进这里。
--
-- 【这段补丁只做两件事】
--   ① 原函数返回 nil 时按 Common 面板兜底（防服务端配置回滚 / 客户端更新删分支）
--   ② 兜底用的构造参数必须是 **3 个**：`Common.new(self, transform, shelf)`
--      依据 Panel_ShopShelf_Common#main/0：
--          super.ctor(self, p1, 'Panel_ShopShelf_Common', ResourceType.UI, p2)
--          self.m_ShopShelfData = p3
--      p1 → `m_Form`（会被调 GetName/SetFrameTimer，必须是 Form_Shop 实例）
--      p2 → 父 transform
--      p3 → `m_ShopShelfData`（Panel_ShopShelfBase 从 `m_ShopShelfData.ProductList`
--           取 m_Products；**写错参数会让 m_ShopShelfData=nil，面板是空壳**）
--      旧版写成 `Common:new(transform, shelf)` 就是错的：冒号把类表当 p1，
--      transform 变 p2、shelf 落不到 p3 ⇒ m_ShopShelfData 永远 nil。
--
-- 【落点】
--   `_CreateShopShelf` 挂在 `require('UI/Form_Shop')` 返回的类表上（自定义 require
--   走 package.loaded 缓存，同路径同一张表 ⇒ 改字段即改原型）。
--   本项目的 `class()` 不给子类设元表，`getmetatable(类表)` 恒为 nil，
--   所以直接改类表字段，别用 getmetatable。
-- ============================================================
do
  if not _G.__WOR_SHOP_SHELF_FALLBACK then
    local okFallback, fallbackError = pcall(function()
      local FS = require('UI/Form_Shop')
      if type(FS) ~= "table" then return end
      local orig = FS._CreateShopShelf
      if type(orig) ~= "function" then return end

      -- ★ 不在这里 require Common 面板：
      --   补丁是在登录刚完成时注入的，那时 UI 资源还没准备好；
      --   提前 require 会让 PanelBase2 的 InstantiateAsync 在错误的时机启动，
      --   实测直接把客户端带崩（script has been destroyed）。
      --   改成「第一次真的需要兜底时才加载」，那时玩家已经在开商店界面了。
      local cached
      local giftCached
      local function get_common()
        if cached == nil then
          local ok, m = pcall(require, 'UI/Panels/Shop/Panel_ShopShelf_Common')
          cached = ok and m or false
        end
        return cached or nil
      end

      local function get_gift()
        if giftCached == nil then
          local ok, m = pcall(require, 'UI/Panels/Shop/Panel_ShopShelf_Gift')
          giftCached = ok and m or false
        end
        return giftCached or nil
      end

      local SIDT = rawget(_G, "ShopShelfIdType")
      local STATIC_SHELF = {
        [1901] = true, [2001] = true, [2101] = true, [2201] = true,
        [2301] = true, [2701] = true,
        [3001] = true, [3002] = true, [3004] = true, [3005] = true,
        [3006] = true, [3007] = true, [3008] = true, [3009] = true,
        [3010] = true, [3011] = true, [3012] = true, [3013] = true,
        [3014] = true, [3015] = true, [3016] = true, [3017] = true,
        [3018] = true, [3019] = true, [3020] = true, [3021] = true,
        [3022] = true,
      }
      local GIFT_SHELF = {
        [199] = true, [1599] = true, [1899] = true,
        [2499] = true, [9401] = true,
      }

      local f = function(self, shelf, shelfId, idType)
        local repair = rawget(_G, '__WOR_MALL_REPAIR')
        if repair and shelf and shelf.OfflineNativeOffer then
          return repair.createNativeOfferPanel(self, shelf)
        end
        if type(shelf) == "table" and GIFT_SHELF[tonumber(shelfId)] and
           (idType == nil or not SIDT or idType == SIDT.Static) then
          local Gift = get_gift()
          if not Gift then return nil end
          local ok, giftPanel = pcall(
            Gift.new, self,
            self.m_ShopContent and self.m_ShopContent.transform,
            shelf)
          if ok and type(giftPanel) == "table" then
            _G.__WOR_SHOP_GIFT_SHELF_FALLBACK_HITS =
              (_G.__WOR_SHOP_GIFT_SHELF_FALLBACK_HITS or 0) + 1
            return giftPanel
          end
          _G.__WOR_SHOP_GIFT_SHELF_FALLBACK_ERROR = tostring(giftPanel)
          return nil
        end
        local panel = orig(self, shelf, shelfId, idType)
        if panel ~= nil then return panel end
        if type(shelf) ~= "table" then return nil end
        if not STATIC_SHELF[tonumber(shelfId)] then return nil end
        -- 只在 Static 货架上兜底：GiftPush 分支原函数也是返回 0 值，
        -- 不加守卫会把礼包推送货架也塞进 Common 面板，行为错乱。
        if SIDT and idType ~= nil and idType ~= SIDT.Static then return nil end
        local Common = get_common()
        if not Common then return nil end
        local ok, c = pcall(Common.new, self,
                            self.m_ShopContent and self.m_ShopContent.transform,
                            shelf)
        if ok and type(c) == "table" then
          _G.__WOR_SHOP_SHELF_FALLBACK_HITS =
            (_G.__WOR_SHOP_SHELF_FALLBACK_HITS or 0) + 1
          return c
        end
        return nil
      end
      FS._CreateShopShelf = f
      _G.__WOR_SHOP_SHELF_FALLBACK = true
    end)
    if not okFallback then
      _G.__WOR_SHOP_SHELF_FALLBACK_ERROR = tostring(fallbackError)
    end
  end
end

-- ============================================================
-- 阶段485d-b：商品全被 IsProductShow 判死（PC 独占端的令牌支付拦截）
--
-- 【实机判据（2026-10-21 夜里，逐字段实测，不是读代码猜的）】
--   1254 件商品全部 BuyNum=0、LimitType=0、LimitNum=0、SoldOutStatus=0、
--   IsOpen=true、价格 PriceIdAndNum 有值 —— 字段一个不缺，但
--   `Service_Shop_Product.IsProductShow(p)` 仍然恒返回 **false**。
--   把每个字段单独改一遍（22 组变异试验）全都还是 false ⇒ 不是数据问题。
--
-- 【反汇编定论】`Service_Shop_Product#main/4` 开头：
--   0031 GETTABUP  'IsWindowsStandAlone'      ← PC 独占端
--   0033 TEST      ; 为假才跳过这 9 条
--   0035 GETTABLE  self.ShopShelfId
--   0036-38 GETTABLE ShopShelfType.WCoinGiftShop(1602) ; EQ
--   0039 JMP +4    ；相等 → 去 0045（正常流程）
--   0040 GETTABLE  self.CanBuyWithToken
--   0041 TEST      ；为真 → 跳过
--   0043 LOADBOOL false
--   0044 RETURN    ← **非 1602 货架 + 不能用令牌买 ⇒ 直接判「不显示」**
--
--   也就是说：**PC 端把「只能令牌/现金买的商品」从普通商店里藏起来**，
--   只留 WCoinGiftShop(1602)。我们的货架是 1901/3008/…（活动货架），
--   product.iCanBuyWithToken 又如实发了 0 ⇒ 全部命中这条 return false。
--   这就是「商店能开、tab 有、货架有、商品区全空」的最后一道闸。
--
-- 【为什么用补丁而不是改服务端字段】
--   把 iCanBuyWithToken 硬发成 1 会让客户端进入令牌支付流程
--   （`IsTokenPriceBuy` → 走 vTokenPrice 分支），而我们的商品没有令牌价，
--   结果更糟：格子能画出来但点购买会走错路径。补丁只把「PC 端隐藏」这一条短路，
--   商品照旧走 PriceIdAndNum 的正常扣费路径（服务端 11755 校验表价）。
-- ============================================================
do
  if not _G.__WOR_SHOP_IPSFIX then
    pcall(function()
      local P = require('UI/Services/Shop/Service_Shop_Product')
      if type(P) ~= "table" or type(P.IsProductShow) ~= "function" then return end
      local orig = P.IsProductShow
      P.IsProductShow = function(p, ...)
        local r = orig(p, ...)
        if r then return r end
        -- 只在「商品本身是可买状态」时才救回来：其余条件（时间/等级/
        -- 前置商品）仍由原函数决定，避免把真·下架商品也画出来。
        if type(p) ~= "table" then return r end
        local staticShelf = {
          [1901] = true, [2001] = true, [2101] = true, [2201] = true,
          [2301] = true, [2701] = true,
          [3001] = true, [3002] = true, [3004] = true, [3005] = true,
          [3006] = true, [3007] = true, [3008] = true, [3009] = true,
          [3010] = true, [3011] = true, [3012] = true, [3013] = true,
          [3014] = true, [3015] = true, [3016] = true, [3017] = true,
          [3018] = true, [3019] = true, [3020] = true, [3021] = true,
          [3022] = true,
        }
        if not staticShelf[tonumber(p.ShopShelfId or p.ShelfId)] then return r end
        local ok = pcall(function()
          if p.IsOpen == false then error("closed") end
          if p.SoldOutStatus ~= nil and p.SoldOutStatus ~= 0 then error("soldout") end
          if p.LimitType ~= nil and p.LimitType ~= 0 then
            if p.BuyNum ~= nil and p.LimitNum ~= nil and p.LimitNum <= p.BuyNum then
              error("limit")
            end
          end
          if p.ShowMinLevel and mtPlayerData():GetLevel() < p.ShowMinLevel then
            error("lowlevel")
          end
          if p.ShowMaxLevel and p.ShowMaxLevel > 0
             and p.ShowMaxLevel < mtPlayerData():GetLevel() then
            error("highlevel")
          end
        end)
        if ok then
          _G.__WOR_SHOP_IPSFIX_HITS = (_G.__WOR_SHOP_IPSFIX_HITS or 0) + 1
          return true
        end
        return r
      end
      _G.__WOR_SHOP_IPSFIX = true
    end)
  end
end

-- ============================================================
-- 阶段498：角色面板 string.format 崩溃（GM 一键全角色之后必现）
--
-- 【症状】GM 面板点「全部英雄满级满星」→ 进英雄列表点任意一个角色 →
--   「发生错误 / 游戏在进行中发生了未知错误」弹窗，面板整块打不开。
--   Player.log 与 Player-prev.log 两条一模一样的：
--     LuaException: .../UI/Widgets/CharactorPanel/Panel_CharactorInfo.lua:189:
--       bad argument #3 to 'format' (number expected, got nil)
--     stack: Panel_CharactorInfo.RefreshView <- Form_CharactorMain.lua:1516
--   同时 Flog 先打一条 `UIBase.DoActive , OnActive error:Form_CharactorMain`。
--
-- 【根因链（反汇编 + 存档实测，不是猜的）】
--   ① 崩溃点就在 main/9（RefreshView）0043..0048：
--        GETTABUP string / GETTABLE format
--        LOADK    ' %d<color=#a2a2a2>/%d</color>'
--        GETTABLE R8 = m_HeroData.iLevel
--        MOVE     R9 = R3            ← R3 来自 0033..0037：
--        GETTABUP CData_UpStar / SELF GetValue_ByID
--        GETTABLE R5 = m_HeroData.iStarLevel / CALL
--        GETTABLE R3 = R3['m_UpperLimit']
--      也就是 `string.format(fmt, iLevel, CData_UpStar[star].m_UpperLimit)`。
--   ② CData_UpStar 表实测只有 7 行：m_ID 1..6（m_IsOpen=1）+ 100（占位）。
--      客户端 mtHeroData():GetHeroMaxStar()（HeroData#main/179）的判据
--      正是「m_IsOpen==1 的最大 m_ID」，答案是 **6**。
--   ③ 但存档里 333 个英雄的 iStarLevel **全是 7**（实测 save.json）。
--      GetValue_ByID(7) 命中 DocAgent 的 defaultElement 占位对象
--      （非 nil，所以 nil 判据挡不住），其 m_UpperLimit = nil → %d 收到 nil → 抛。
--   ④ 7 是谁写进去的：旧 `act_hero_max` 取 `battle_attr.valid_stars(base)[-1]`，
--      而那张表直读 cfgdata.json 的 growing 快照，里面混进了**不是星级**的键：
--        500 → 337 个 baseId（m_StarAttributes 空表）
--        7   → 316 个 baseId（同样空表，是「觉醒满」的残留列）
--      它们是 Growing 的列值，不是 UpStar 的行。
--
-- 【服务端侧已修（本轮同时改的，这才是根治）】
--   hero_cfg.open_stars() 成为「星级有效集」的唯一权威（= UpStar 里 m_IsOpen==1）；
--   hero_cfg.valid_stars / battle_attr.valid_stars 都与之求交；
--   gamedata._repair_hero_stars 在 load() 里把老档的 7/500 夹回 <=6 并重算等级上限；
--   act_hero_max 改成「先定星、再按该星上限定级」。
--
-- 【为什么还要这层客户端补丁】
--   服务端修完之后，任何一条**新**路径（活动、竞技、跨服、以后加的 GM 动作）
--   只要再写出一个非法星级，崩的都是角色面板，而且症状是「整个 Form 打不开」，
--   不是一个格子画不出来 —— 代价太大。这里在**数据出口**夹一次：
--   GetValue_ByID 拿不到带 m_UpperLimit 的行时，改返回「<= 请求星级的最大合法行」。
--   这样即使星级越界，面板显示的是该英雄的真实等级上限（比如 7 星显示 /60），
--   而不是 nil 崩。不改任何业务判据：合法星级照旧原样返回。
-- ============================================================
do
  local ok, err = pcall(function()
    local C = _G.CData_UpStar
    if type(C) ~= "table" then return end
    if rawget(_G, "__WOR_UPSTAR_ORIG") ~= nil then return end
    local orig = C.GetValue_ByID
    if type(orig) ~= "function" then return end
    _G.__WOR_UPSTAR_ORIG = orig

    -- 合法行快照（UpStar 是静态表，扫一次就够；100 号占位行排除）
    local function open_rows(self)
      local out = {}
      local ok2, all = pcall(function() return self:GetAll() end)
      if ok2 and type(all) == "table" then
        for k, row in pairs(all) do
          local sid = tonumber(k)
          if sid and sid ~= 100 and type(row) == "table"
             and tonumber(row.m_IsOpen) == 1
             and type(row.m_UpperLimit) == "number" then
            out[#out + 1] = { id = sid, row = row }
          end
        end
      end
      return out
    end

    C.GetValue_ByID = function(self, id, ...)
      local row = orig(self, id, ...)
      if type(row) == "table" and type(row.m_UpperLimit) == "number" then
        return row
      end
      local want = tonumber(id) or 0
      local best, bestRow = -1, nil
      for _, it in ipairs(open_rows(self)) do
        if it.id <= want and it.id > best then
          best, bestRow = it.id, it.row
        end
      end
      if bestRow then
        _G.__WOR_UPSTAR_FIX_HITS = (_G.__WOR_UPSTAR_FIX_HITS or 0) + 1
        return bestRow
      end
      return row
    end
    _G.__WOR_UPSTAR_PATCH = true
  end)
  _G.__WOR_UPSTAR_DONE = ok and true or tostring(err)
end

-- ============================================================
-- N1-3 通关后的英雄升级引导必须选中伏塔斯（baseId=2015）
--
-- 官方 battleend_1001003 在打开角色页前只用 2015 做“是否拥有英雄”判断；
-- Form_BattleEnd.OnUpHeroClicked 随后却无参数调用 ShowUI。角色页拿不到目标 UID，
-- 就会选排序后的第一名。新档此时卡米尔排第一，因此引导错误地要求升级卡米尔。
--
-- Form_CharactorMain.SetInitParam / SelectHeroWithHeroId 的参数实际是 iHeroId（存档
-- UID），不是 baseId。这里只在 N1-3 结算引导仍为当前脚本时，从 2015 查出该档
-- 的真实 UID 并作为角色页初始参数传入；普通结算和手动打开角色页仍走原函数。
-- ============================================================
do
  if not _G.__WOR_N13_VORTAS_GUIDE_PATCHED then
    pcall(function()
      local BattleEnd = require('UI/Form_BattleEnd')
      if type(BattleEnd) ~= "table" then return end
      local orig = BattleEnd.OnUpHeroClicked
      if type(orig) ~= "function" then return end

      BattleEnd.OnUpHeroClicked = function(self, ...)
        local guide = type(rawget(_G, "mtGameGuide")) == "function"
          and mtGameGuide() or nil
        local script = type(guide) == "table" and guide.m_curScript or nil
        if type(script) == "table"
           and script.m_ScriptName == "battleend_1001003" then
          local heroData = type(rawget(_G, "mtHeroData")) == "function"
            and mtHeroData() or nil
          local vortas = type(heroData) == "table"
            and heroData:GetHeroDataById(2015) or nil
          local uid = type(vortas) == "table" and tonumber(vortas.iHeroId) or nil
          if uid and uid > 0 then
            if type(self.GetWaitToCanButton) == "function"
               and self:GetWaitToCanButton() then
              return
            end
            _G.__WOR_N13_VORTAS_GUIDE_HITS =
              (_G.__WOR_N13_VORTAS_GUIDE_HITS or 0) + 1
            return ShowUI(UIDefines.ID_FORM_CHARACTORMAIN, uid)
          end
        end
        return orig(self, ...)
      end
      _G.__WOR_N13_VORTAS_GUIDE_PATCHED = true
    end)
  end
end

-- ============================================================
-- N1-6 首次通关引导补偿
--
-- 官方 battleend_1001061 的入口不是检查 IsStagePass，而是严格检查：
--   PlayerRecord["STAGEFIGHTNUM_1001061"] == 1
-- 离线链路此前漏掉结算引导后，玩家重打 N1-6 会把该值继续累加；即使引导
-- 存档仍未完成，原生 NodeQuery 也会直接走 No 分支并让整段脚本立即结束。
--
-- 这里只在原生引导尚未执行、目标确为 1001061 且次数 > 1 时，调用原入口
-- 期间临时恢复首次通关判据，随后无论成功或报错都还原真实次数。后续节点、
-- UI、英雄进阶和 N1-7 跳转全部仍由客户端原生 battleend 脚本负责。
-- ============================================================
if rawget(_G, "__WOR_ENABLE_TUTORIAL")
   and not rawget(_G, "__WOR_N16_BATTLE_END_GUIDE_PATCHED") then
  local okPatch, patchErr = pcall(function()
    local guide = mtGameGuide()
    local mt = type(guide) == "table" and getmetatable(guide) or nil
    local class = type(mt) == "table" and mt.__index or nil
    if type(class) ~= "table"
       or type(class.TryDoBattleEndGuide) ~= "function" then
      return
    end

    local N16_STORY = 1001061
    local original = class.TryDoBattleEndGuide
    _G.__WOR_N16_BATTLE_END_GUIDE_ORIG = original

    class.TryDoBattleEndGuide = function(self, stageId, ...)
      if tonumber(stageId) ~= N16_STORY then
        return original(self, stageId, ...)
      end

      local executed = false
      pcall(function()
        executed = self:IsOldBattleEndGuideExecuted(N16_STORY) == true
      end)
      if executed then
        return original(self, stageId, ...)
      end

      local record = type(rawget(_G, "mtPlayerRecord")) == "function"
        and mtPlayerRecord() or nil
      local prefix = rawget(_G, "STAGEFIGHTNUM")
      if record == nil or type(prefix) ~= "string"
         or type(record.GetIntPrefs) ~= "function"
         or type(record.SetIntPrefs) ~= "function" then
        return original(self, stageId, ...)
      end

      local key = prefix .. tostring(N16_STORY)
      local count = tonumber(record:GetIntPrefs(key, 0)) or 0
      if count <= 1 then
        return original(self, stageId, ...)
      end

      record:SetIntPrefs(key, 1)
      local result = table.pack(pcall(original, self, stageId, ...))
      record:SetIntPrefs(key, count)
      if not result[1] then
        error(result[2])
      end

      _G.__WOR_N16_BATTLE_END_GUIDE_HITS =
        (_G.__WOR_N16_BATTLE_END_GUIDE_HITS or 0) + 1
      return table.unpack(result, 2, result.n)
    end
    _G.__WOR_N16_BATTLE_END_GUIDE_PATCHED = true
  end)
  if not okPatch then
    _G.__WOR_N16_BATTLE_END_GUIDE_PATCH_ERROR =
      tostring(patchErr):sub(1, 300)
  end
end

-- ============================================================
-- Old-client shop compatibility.
-- ============================================================
do
  if not rawget(_G, "__WOR_OFFLINE_SHOP_COMPAT_PATCHED") then
    local okCompat, compatErr = pcall(function()
      local LEGACY_ART = {
        [401002] = "zgame/shop/Item_15018_all.png",
        [401004] = "zgame/shop/Shop_item_0001_all.png",
        [401006] = "zgame/shop/Item_5001_all.png",
        [401008] = "zgame/shop/Item_15017_all.png",
        [401009] = "zgame/shop/Item_2001_all.png",
        [401010] = "zgame/shop/EXP_all.png",
        [308005] = "zgame/shop/shop_dailyvalue_gift1_all.png",
        [501001] = "zgame/shop/shop_dailyvalue_gift1_all.png",
        [501002] = "zgame/shop/shop_dailyvalue_gift1_all.png",
        [502001] = "zgame/shop/shop_dailyvalue_gift2_all.png",
        [502002] = "zgame/shop/shop_dailyvalue_gift2_all.png",
        [503001] = "zgame/shop/shop_dailyvalue_gift4_all.png",
        [817001] = "zgame/shop/pushgift_New/Pushgift_Heropack_Ain_New_New_all.png",
        [817002] = "zgame/shop/pushgift_New/Pushgift_Heropack_Nauvras_New_all.png",
      }

      local DIAMOND_SKU_PID = {
        diamond_50_1 = 9900001,
        diamond_100_1 = 9900002,
        diamond_200_1 = 9900003,
        diamond_300_1 = 9900004,
        diamond_500_1 = 9900005,
        diamond_1000_1 = 9900006,
      }
      local GIFT_SKU_PID = {
        ["diamond_29.99&45"] = 817001,
        ["diamond_49.99&63"] = 817002,
      }

      local function skuProductId(sku)
        return DIAMOND_SKU_PID[sku] or GIFT_SKU_PID[sku]
      end
      local DIAMOND_SKU_BUY = rawget(_G, "__WOR_DIAMOND_SKU_BUY")
      if type(DIAMOND_SKU_BUY) ~= "table" then
        DIAMOND_SKU_BUY = rawget(_G, "__WOR_DIAMOND_SKU_BUY_BOOTSTRAP") or {}
        _G.__WOR_DIAMOND_SKU_BUY = DIAMOND_SKU_BUY
      end

      local function productId(value, depth)
        depth = depth or 0
        if depth > 3 then return 0 end
        local direct = tonumber(value)
        if direct and direct > 0 then return direct end
        if type(value) ~= "table" then return 0 end
        for _, key in ipairs({"Id", "ProductId", "productId", "iProductId"}) do
          local pid = tonumber(value[key])
          if pid and pid > 0 then return pid end
        end
        if type(value.ProductList) == "table" then
          return productId(value.ProductList[1], depth + 1)
        end
        return 0
      end

      local function productSku(value, depth)
        depth = depth or 0
        if depth > 3 then return nil end
        if type(value) == "string" and skuProductId(value) then return value end
        if type(value) ~= "table" then return nil end
        for _, key in ipairs({"m_sProductId", "sProductId", "StoreProductId",
                              "storeProductId", "ProductId", "productId"}) do
          local sku = value[key]
          if type(sku) == "string" and skuProductId(sku) then return sku end
        end
        for _, key in ipairs({"Product", "product", "Data", "data", "ProductList",
                              "StoreConfig", "m_StoreConfig"}) do
          local nested = value[key]
          if type(nested) == "table" then
            local sku = productSku(nested[1] or nested, depth + 1)
            if sku then return sku end
          end
        end
        return nil
      end

      local shop = mtShopData()
      local mt = type(shop) == "table" and getmetatable(shop) or nil
      local class = type(mt) == "table" and mt.__index or nil
      if type(class) ~= "table" or type(class.SendMessage_Shop_Buy) ~= "function" then
        error("shop class unavailable")
      end

      local giftArtBundles = {
        [817001] = {
          file = "pushgift_heropack_ain_new_new_all_windows.unity3d",
          asset = "assets/art/tmp/pushgift_heropack_ain_new_new_all.png",
        },
        [817002] = {
          file = "pushgift_heropack_nauvras_new_all_windows.unity3d",
          asset = "assets/art/tmp/pushgift_heropack_nauvras_new_all.png",
        },
        [892001] = {
          file = "shop_bundle_pic_1_new_all_windows.unity3d",
          asset = "assets/art/tmp/shop_bundle_pic_1_new_all.png",
        },
        [893001] = {
          file = "shop_bundle_pic_2_new_all_windows.unity3d",
          asset = "assets/art/tmp/shop_bundle_pic_2_new_all.png",
        },
      }
      local FALLBACK_GIFT_ART = {
        file = "pushgift_gold_1_new_all_windows.unity3d",
        asset = "assets/art/tmp/pushgift_gold_1_new_all.png",
      }
      local loadedGiftArt = {}

      local function isPublishedGift(pid)
        pid = tonumber(pid) or 0
        if giftArtBundles[pid] ~= nil then return true end
        return (pid >= 199001 and pid <= 199999)
            or (pid >= 304001 and pid <= 308999)
            or (pid >= 1599001 and pid <= 1599999)
            or (pid >= 1899001 and pid <= 1899999)
            or (pid >= 2499001 and pid <= 2499999)
            or (pid >= 9401001 and pid <= 9401999)
      end

      local function dynamicGiftArt(pid)
        pid = tonumber(pid) or 0
        local fixed = giftArtBundles[pid]
        if fixed ~= nil then return fixed end
        if not isPublishedGift(pid) then return nil end
        local product
        pcall(function() product = mtShopData():GetShopProductData(pid) end)
        local art = type(product) == "table" and product.ProductArt or nil
        -- Atlas names and empty return-shop art are native, not failed CDN URLs.
        if type(art) ~= "string" or not art:match('^zgame/') then return nil end
        art = art:match("^[^;]+") or art
        art = art:gsub("\\", "/")
        local leaf = art:match("([^/]+)$") or ""
        local stem = leaf:gsub("%.[Pp][Nn][Gg]$", ""):lower()
        if stem == "" then return FALLBACK_GIFT_ART end
        return {
          file = stem .. "_windows.unity3d",
          asset = "assets/art/tmp/" .. stem .. ".png",
          fallback = true,
        }
      end

      local function loadGiftSprite(spec)
        if spec == nil then return nil, "missing art spec" end
        local entry = loadedGiftArt[spec.file]
        if entry ~= nil then return entry end
        local portable = rawget(_G, "__WOR_MALL_NATIVE_ART")
        if portable and type(portable.spriteForBundle) == "function" then
          entry = portable.spriteForBundle(spec.file)
          if entry then
            loadedGiftArt[spec.file] = entry
            return entry
          end
        end
        local root = tostring(CS.UnityEngine.Application.persistentDataPath)
        local path = root .. "/cacheimages/" .. spec.file
        if not CS.System.IO.File.Exists(path) then
          loadedGiftArt[spec.file] = false
          return nil, "missing local gift art"
        end
        local bundle = CS.UnityEngine.AssetBundle.LoadFromFile(path)
        if bundle == nil then
          loadedGiftArt[spec.file] = false
          return nil, "unable to load " .. path
        end
        local sprite = bundle:LoadAsset(spec.asset, typeof(CS.UnityEngine.Sprite))
        if sprite == nil then
          bundle:Unload(false)
          loadedGiftArt[spec.file] = false
          return nil, "sprite missing: " .. spec.asset
        end
        entry = {bundle = bundle, sprite = sprite, path = path}
        loadedGiftArt[spec.file] = entry
        return entry
      end

      local function applyLocalGiftArt(image, pid)
        local spec = dynamicGiftArt(pid)
        if image == nil or spec == nil then return false end
        local ok, result = pcall(function()
          local entry, why = loadGiftSprite(spec)
          if not entry then
            if spec.fallback then
              entry, why = loadGiftSprite(FALLBACK_GIFT_ART)
            end
            if not entry then error(why or "gift sprite unavailable") end
          end
          image.sprite = entry.sprite
          image.enabled = true
          return entry.path
        end)
        _G.__WOR_OFFLINE_GIFT_ART_PID = tonumber(pid)
        _G.__WOR_OFFLINE_GIFT_ART_OK = ok and result ~= nil
        if ok then
          _G.__WOR_OFFLINE_GIFT_ART_PATH = tostring(result)
          _G.__WOR_OFFLINE_GIFT_ART_ERROR = nil
          return true
        end
        _G.__WOR_OFFLINE_GIFT_ART_ERROR = tostring(result):sub(1, 500)
        return false
      end

      local okGiftDetail, giftDetail = pcall(require, "UI/Form_ConstGiftDetail")
      if okGiftDetail and type(giftDetail) == "table" and
         type(giftDetail._OnChange_Product_IconName) == "function" then
        local function refreshLocalGiftArt(self)
          local pid = tonumber(self.m_iProductId) or 0
          if dynamicGiftArt(pid) == nil then return end
          local function setGiftArt()
            applyLocalGiftArt(self.m_ImageProduct_Image, pid)
            applyLocalGiftArt(self.m_ImageProduct2_Image, pid)
          end
          setGiftArt()
          if type(self.SetTimer) == "function" then
            self:SetTimer("OfflineGiftArt" .. tostring(pid) .. "A", 0.35,
                          setGiftArt)
            self:SetTimer("OfflineGiftArt" .. tostring(pid) .. "B", 1.20,
                          setGiftArt)
          end
        end

        _G.__WOR_OFFLINE_GIFT_ICON_CHANGE_ORIG =
          giftDetail._OnChange_Product_IconName
        giftDetail._OnChange_Product_IconName = function(self, spriteName, ...)
          local result = table.pack(_G.__WOR_OFFLINE_GIFT_ICON_CHANGE_ORIG(
            self, spriteName, ...))
          refreshLocalGiftArt(self)
          return table.unpack(result, 1, result.n)
        end

        if type(giftDetail.RefreshView) == "function" then
          _G.__WOR_OFFLINE_GIFT_REFRESH_ORIG = giftDetail.RefreshView
          giftDetail.RefreshView = function(self, ...)
            local result = table.pack(_G.__WOR_OFFLINE_GIFT_REFRESH_ORIG(
              self, ...))
            refreshLocalGiftArt(self)
            return table.unpack(result, 1, result.n)
          end
        end
      end

      local function patchGiftShelf(moduleName, imageName)
        local ok, panel = pcall(require, moduleName)
        if not ok or type(panel) ~= "table" or
           type(panel._OnBindItem) ~= "function" then return end
        local original = panel._OnBindItem
        panel._OnBindItem = function(self, cache, go, idx, ...)
          local result = table.pack(original(self, cache, go, idx, ...))
          local displayedName = ""
          pcall(function()
            displayedName = tostring(cache:Text("c_Text_Gift_Name").text or "")
          end)
          displayedName = displayedName:gsub("<[^>]->", "")
                                   :gsub("%s+", " "):match("^%s*(.-)%s*$") or ""
          local products = type(self.m_Products) == "table" and
                           self.m_Products or {}
          local selectedProduct = nil
          local matches = 0
          for _, candidate in ipairs(products) do
            local candidateName = tostring(candidate and candidate.ItemsName or "")
            candidateName = candidateName:gsub("<[^>]->", "")
                                         :gsub("%s+", " "):match("^%s*(.-)%s*$") or ""
            if candidateName ~= "" and candidateName == displayedName then
              selectedProduct = candidate
              matches = matches + 1
            end
          end
          if matches ~= 1 then
            local indexed = products[(tonumber(idx) or 0) + 1]
            local indexedName = tostring(indexed and indexed.ItemsName or "")
            indexedName = indexedName:gsub("<[^>]->", "")
                                     :gsub("%s+", " "):match("^%s*(.-)%s*$") or ""
            selectedProduct = indexedName == displayedName and indexed or nil
          end
          local pid = productId(selectedProduct)
          if dynamicGiftArt(pid) ~= nil and cache ~= nil then
            local function setArt()
              local image = cache:Image(imageName)
              if applyLocalGiftArt(image, pid) then
                image.preserveAspect = true
              end
            end
            setArt()
            if self.m_Form ~= nil and type(self.m_Form.SetTimer) == "function" then
              self.m_Form:SetTimer("OfflineGiftShelfArt" .. tostring(pid),
                                   0.40, setArt)
            end
          end
          return table.unpack(result, 1, result.n)
        end
      end

      patchGiftShelf("UI/Panels/Shop/Panel_ShopShelf_Gift",
                     "c_Image_Gift_Icon")
      patchGiftShelf("UI/Panels/Shop/Panel_ShopDailyVaue", "c_GiftIcon")

      -- Gift shelves retain the native card grid and open Form_ConstGiftDetail.
      -- Do not embed a second purchase panel or replace cards with selectors.

      -- Shelf 817 is rendered by Panel_OpenServicePackage, not the generic
      -- gift-detail/common-shelf panels above.  Its remote PopPic paths do not
      -- exist in this client build, so the failed async request leaves the
      -- full panel white.  Apply the two matching local sprites after the
      -- stock refresh, then reapply them after its async callbacks can run.
      local okOpenPackage, openPackage = pcall(
        require, "UI/Widgets/Shop/Panel_OpenServicePackage")
      if okOpenPackage and type(openPackage) == "table" and
         type(openPackage._RefreshGiftPush) == "function" and
         not rawget(_G, "__WOR_OFFLINE_OPEN_PACKAGE_ART_PATCHED") then
        _G.__WOR_OFFLINE_OPEN_PACKAGE_ART_PATCHED = true
        _G.__WOR_OFFLINE_OPEN_PACKAGE_REFRESH_ORIG =
          openPackage._RefreshGiftPush

        openPackage._RefreshGiftPush = function(self, ...)
          local result = table.pack(
            _G.__WOR_OFFLINE_OPEN_PACKAGE_REFRESH_ORIG(self, ...))
          local pid = productId(self.m_OpenPackageDta)
          if dynamicGiftArt(pid) ~= nil then
            local function setGiftArt()
              if productId(self.m_OpenPackageDta) ~= pid then return end
              applyLocalGiftArt(self.m_PopPic_Image, pid)
            end
            setGiftArt()
            if self.m_Form ~= nil and
               type(self.m_Form.SetTimer) == "function" then
              self.m_Form:SetTimer(
                "OfflineOpenGiftArt" .. tostring(pid) .. "A",
                0.35, setGiftArt)
              self.m_Form:SetTimer(
                "OfflineOpenGiftArt" .. tostring(pid) .. "B",
                1.20, setGiftArt)
            end
          end
          return table.unpack(result, 1, result.n)
        end
      end

      -- The two recommendation login gifts use a dedicated delay-gift panel.
      -- Their ProductArt bundles exist in cacheimages, but this old client does
      -- not resolve those newer remote paths.  Reapply the local sprite after
      -- both the stock refresh and its late image callbacks.
      local okDelayGift, delayGift = pcall(
        require, "UI/Widgets/Shop/Panel_ShopShelf_DelayGift")
      if okDelayGift and type(delayGift) == "table" and
         type(delayGift._RefreshView) == "function" and
         not rawget(_G, "__WOR_OFFLINE_DELAY_GIFT_ART_PATCHED") then
        _G.__WOR_OFFLINE_DELAY_GIFT_ART_PATCHED = true
        _G.__WOR_OFFLINE_DELAY_GIFT_REFRESH_ORIG = delayGift._RefreshView

        delayGift._RefreshView = function(self, ...)
          local result = table.pack(
            _G.__WOR_OFFLINE_DELAY_GIFT_REFRESH_ORIG(self, ...))
          local pid = productId(self.m_Product)
          if pid == 892001 or pid == 893001 then
            local function setDelayGiftArt()
              if applyLocalGiftArt(self.m_giftBg_Image, pid) then
                _G.__WOR_OFFLINE_DELAY_GIFT_ART_HITS =
                  (rawget(_G, "__WOR_OFFLINE_DELAY_GIFT_ART_HITS") or 0) + 1
              end
            end
            setDelayGiftArt()
            if self.m_Form ~= nil and
               type(self.m_Form.SetTimer) == "function" then
              self.m_Form:SetTimer(
                "OfflineDelayGiftArt" .. tostring(pid) .. "A",
                0.35, setDelayGiftArt)
              self.m_Form:SetTimer(
                "OfflineDelayGiftArt" .. tostring(pid) .. "B",
                1.20, setDelayGiftArt)
            end
          end
          return table.unpack(result, 1, result.n)
        end
      end

      local originalGet = class.GetShopProductData
      if type(originalGet) == "function" then
        class.GetShopProductData = function(self, value, ...)
          local product = originalGet(self, value, ...)
          local pid = productId(product)
          if pid <= 0 then pid = productId(value) end
          if type(product) == "table" then
            for _, key in ipairs({"ItemsName", "ItemsDesc"}) do
              local text = product[key]
              if type(text) == "string" then
                product[key] = text:gsub("^%s+", ""):gsub("%s+$", "")
              end
            end
            if pid >= 401001 and pid <= 401999 then
              -- These ProductArt paths are absent in this old client build.
              -- ProductArt comes from __index, so nil exposes the bad value
              -- again. An empty string also prevents its asynchronous failure
              -- callback from overwriting the Atlas_Item sprite below.
              product.ProductArt = ""
            end
          end
          return product
        end
      end

      local okCommon, common = pcall(require, "UI/Panels/Shop/Panel_ShopShelf_Common")
      if okCommon and type(common) == "table" then
        if type(common._OnBindItemShelf40) == "function" then
          _G.__WOR_OFFLINE_BIND_SHELF40_ORIG = common._OnBindItemShelf40
          common._OnBindItemShelf40 = function(self, cache, go, idx, ...)
            local productIndex = (tonumber(idx) or 0) + 1
            local product = type(self.m_Products) == "table" and
                            self.m_Products[productIndex] or nil
            local pid = productId(product)
            -- The stock binder starts an asynchronous ProductArt request.  If
            -- the unavailable path is left in place, its failure callback can
            -- clear the Atlas_Item sprite after our first successful set.  Do
            -- this before the binder runs; a later click otherwise appears to
            -- fix only the recycled cell that was bound for a second time.
            if pid >= 401001 and pid <= 401999 and type(product) == "table" then
              pcall(function() product.ProductArt = "" end)
            end
            local result = table.pack(_G.__WOR_OFFLINE_BIND_SHELF40_ORIG(
              self, cache, go, idx, ...))
            if pid >= 401001 and pid <= 401999 and cache ~= nil then
              pcall(function()
                local itemCfg = mtItemData():GetItemCfgById(
                  tonumber(product.ItemId) or 0)
                local itemRes = type(itemCfg) == "table" and
                                itemCfg.m_ItemRes or nil
                local icon = cache:Image("c_ProductIcon")
                if type(itemRes) == "string" and itemRes ~= "" and icon then
                  -- Atlas_Item_Part is a physical asset-bundle split.  The
                  -- UI extension expects the logical atlas name and resolves
                  -- the split internally, as the stock item UI does.
                  local atlasName = "Atlas_Item"
                  local function setCompatIcon()
                      local okAtlas, atlasErr = pcall(function()
                        icon:SetAtlasSprite(atlasName, itemRes)
                        icon.enabled = true
                        local rect = icon.rectTransform
                        if rect ~= nil then
                          local width = tonumber(rect.rect.width) or 0
                          local height = tonumber(rect.rect.height) or 0
                          -- Empty ProductArt callbacks collapse the first two
                          -- shelf-401 icons to 2x2 even though the atlas sprite
                          -- itself loaded. Restore the normal item-cell size on
                          -- every retry so late callbacks cannot hide it again.
                          if width < 32 or height < 32 then
                            rect.sizeDelta = CS.UnityEngine.Vector2(100, 100)
                            _G.__WOR_OFFLINE_SHELF401_ICON_SIZE_HITS =
                              (rawget(_G, "__WOR_OFFLINE_SHELF401_ICON_SIZE_HITS") or 0) + 1
                          end
                        end
                      end)
                      if okAtlas and icon.sprite ~= nil then
                        _G.__WOR_OFFLINE_SHELF401_ICON_ATLAS_HITS =
                          (rawget(_G, "__WOR_OFFLINE_SHELF401_ICON_ATLAS_HITS") or 0) + 1
                      else
                        _G.__WOR_OFFLINE_SHELF401_ICON_ATLAS_ERROR =
                          tostring(atlasErr or "sprite=nil")
                      end
                      _G.__WOR_OFFLINE_SHELF401_ICON_HITS =
                        (rawget(_G, "__WOR_OFFLINE_SHELF401_ICON_HITS") or 0) + 1
                  end
                  -- One immediate set handles cached sprites.  Two delayed
                  -- passes cover initial atlas loading and any late stock UI
                  -- callback without requiring the player to click a cell.
                  setCompatIcon()
                  local timerBase = "SetImageCompat" .. tostring(pid) .. "_" ..
                                    tostring(idx) .. "_"
                  self.m_Form:SetTimer(timerBase .. "1", 0.35, setCompatIcon)
                  self.m_Form:SetTimer(timerBase .. "2", 1.20, setCompatIcon)
                end
              end)
            end
            return table.unpack(result, 1, result.n)
          end
        end

        if type(common._OnBindItemShelfDiamond) == "function" then
          _G.__WOR_OFFLINE_BIND_DIAMOND_ORIG = common._OnBindItemShelfDiamond
          common._OnBindItemShelfDiamond = function(self, cache, go, idx, ...)
            local result = table.pack(_G.__WOR_OFFLINE_BIND_DIAMOND_ORIG(
              self, cache, go, idx, ...))
            local productIndex = (tonumber(idx) or 0) + 1
            local product = type(self.m_Products) == "table" and
                            self.m_Products[productIndex] or nil
            local config = type(product) == "table" and product.StoreConfig or nil
            local sku = type(config) == "table" and config.m_sProductId or nil
            if type(sku) == "string" and DIAMOND_SKU_PID[sku] and
               (tonumber(DIAMOND_SKU_BUY[sku]) or 0) == 0 then
              pcall(function()
                cache:Text("c_BonusText").text =
                  GetCommonText(DocDefines.STR_Topupword_01)
                cache:Text("c_Text_BonusNum").text =
                  string.format("+%d", tonumber(config.m_FirstDiamondNum) or 0)
                _G.__WOR_OFFLINE_DIAMOND_FIRST_DISPLAY_HITS =
                  (rawget(_G, "__WOR_OFFLINE_DIAMOND_FIRST_DISPLAY_HITS") or 0) + 1
              end)
            end
            return table.unpack(result, 1, result.n)
          end
        end
      end

      local function sendOfflinePurchase(self, value)
        local sku = productSku(value)
        local pid = sku and skuProductId(sku) or productId(value)
        if pid <= 0 then return false end
        if sku then
          _G.__WOR_OFFLINE_SHOP_PENDING = {pid = pid, sku = sku, num = 1}
          _G.__WOR_OFFLINE_CASH_PURCHASE_HITS =
            (rawget(_G, "__WOR_OFFLINE_CASH_PURCHASE_HITS") or 0) + 1
          self:SendMessage_Shop_Buy(pid, 1, 0, true, nil)
          return true
        end
        local product = nil
        pcall(function() product = self:GetShopProductData(pid) end)
        if type(product) ~= "table" then return false end
        local bought = tonumber(product.BuyNum) or 0
        local limit = tonumber(product.LimitNum) or 0
        if limit > 0 and bought >= limit then return false end
        local activityId = tonumber(product.iActivityId or product.ActivityId)
        _G.__WOR_OFFLINE_SHOP_PENDING = {pid = pid, before = bought, num = 1}
        _G.__WOR_OFFLINE_CASH_PURCHASE_HITS =
          (rawget(_G, "__WOR_OFFLINE_CASH_PURCHASE_HITS") or 0) + 1
        self:SendMessage_Shop_Buy(pid, 1, 0, true, activityId)
        return true
      end

      -- Shelf 401's stock popup reaches UseAndBuyItem first in this client
      -- build, and that legacy online path never submits 11755 offline. Keep
      -- the stock card click/popup intact, but submit directly on confirmation.
      local okPopup, popup = pcall(require, "UI/Form_PVPShopPopUp")
      if okPopup and type(popup) == "table" and
         type(popup.OnSpecialBtnClicked) == "function" then
        _G.__WOR_OFFLINE_SHOP_POPUP_BUY_ORIG = popup.OnSpecialBtnClicked
        popup.OnSpecialBtnClicked = function(self, ...)
          local product = type(self.m_Product) == "table" and self.m_Product or nil
          local pid = productId(product)
          if pid >= 401001 and pid <= 401999 then
            local buyNum = 1
            local value = type(self.m_BuyValue) == "table" and self.m_BuyValue.value or nil
            if type(getIntPart) == "function" then
              local okNum, parsed = pcall(getIntPart, value)
              if okNum then buyNum = tonumber(parsed) or buyNum end
            else
              buyNum = tonumber(value) or buyNum
            end
            buyNum = math.max(1, math.floor(buyNum))

            local price = type(product.PriceIdAndNum) == "table" and
                          product.PriceIdAndNum[1] or nil
            local currencyId = type(price) == "table" and
                               tonumber(price.iID or price.Id or price.ItemId) or 0
            local bought = tonumber(product.BuyNum) or 0
            local activityId = tonumber(self.m_ActivityId or
                                        product.iActivityId or product.ActivityId)
            _G.__WOR_OFFLINE_SHOP_PENDING = {
              pid = pid, before = bought, num = buyNum
            }
            _G.__WOR_OFFLINE_SHELF401_POPUP_HITS =
              (rawget(_G, "__WOR_OFFLINE_SHELF401_POPUP_HITS") or 0) + 1
            mtShopData():SendMessage_Shop_Buy(
              pid, buyNum, currencyId, true, activityId)
            self:Hide()
            return
          end
          return _G.__WOR_OFFLINE_SHOP_POPUP_BUY_ORIG(self, ...)
        end
      end

      if type(class.CashPurchaseByProductId) == "function" then
        _G.__WOR_OFFLINE_CASH_PURCHASE_BY_ID_ORIG = class.CashPurchaseByProductId
        class.CashPurchaseByProductId = function(self, value, ...)
          if sendOfflinePurchase(self, value) then return end
          return _G.__WOR_OFFLINE_CASH_PURCHASE_BY_ID_ORIG(self, value, ...)
        end
      end

      -- Panel_ShopDailyVaue uses CashPurchase directly in this client build.
      if type(class.CashPurchase) == "function" then
        _G.__WOR_OFFLINE_CASH_PURCHASE_ORIG = class.CashPurchase
        class.CashPurchase = function(self, value, ...)
          if sendOfflinePurchase(self, value) then return end
          return _G.__WOR_OFFLINE_CASH_PURCHASE_ORIG(self, value, ...)
        end
      end

      -- The stock handler broadcasts ShopBuySuccess but does not update BuyNum.
      -- Update it before that broadcast so free cards immediately become sold out.
      if type(class.HandlerMessage_Shop_Buy) == "function" then
        _G.__WOR_OFFLINE_SHOP_BUY_HANDLER_ORIG = class.HandlerMessage_Shop_Buy
        class.HandlerMessage_Shop_Buy = function(self, msg, rspcode, ...)
          local pending = rawget(_G, "__WOR_OFFLINE_SHOP_PENDING")
          if type(pending) == "table" and (rspcode == nil or tonumber(rspcode) == 0) then
            if pending.sku and DIAMOND_SKU_PID[pending.sku] then
              DIAMOND_SKU_BUY[pending.sku] =
                (tonumber(DIAMOND_SKU_BUY[pending.sku]) or 0) +
                (tonumber(pending.num) or 1)
            end
            local product = nil
            pcall(function() product = self:GetShopProductData(pending.pid) end)
            if type(product) == "table" then
              local current = tonumber(product.BuyNum) or 0
              local wanted = math.max(current, (tonumber(pending.before) or current) +
                                              (tonumber(pending.num) or 1))
              local limit = tonumber(product.LimitNum) or 0
              if limit > 0 then wanted = math.min(wanted, limit) end
              product.BuyNum = wanted
            end
            _G.__WOR_OFFLINE_SHOP_PENDING = nil
          end
          local result = table.pack(
            _G.__WOR_OFFLINE_SHOP_BUY_HANDLER_ORIG(self, msg, rspcode, ...))
          return table.unpack(result, 1, result.n)
        end
      end

      -- Old first-charge activity data was removed from the captured activity
      -- response, although the 1.6.39 client still builds the shelf from it.
      local activity = mtActivityData()
      local activityMt = type(activity) == "table" and getmetatable(activity) or nil
      local activityClass = type(activityMt) == "table" and activityMt.__index or nil
      -- These activity methods are shared by the lobby and many unrelated
      -- activities in the 1.6.39 client. Overriding them during login can
      -- stop lobby construction and leave the screen black. Keep the shop
      -- response compatibility below/above, but do not mutate mtActivityData
      -- globally; page-local month-card support must be added separately.
      if false and type(activityClass) == "table" then
        local originalFirstChargeProductId = activityClass.GetFirstChargeShopProductId
        local originalCheckFirstChargeData = activityClass.CheckFirstChargeData
        local originalGetFirstChargeRewards = activityClass.GetFirstChargeRewards

        activityClass.GetFirstChargeShopProductId = function(self, ...)
          local ok, value = false, nil
          if type(originalFirstChargeProductId) == "function" then
            ok, value = pcall(originalFirstChargeProductId, self, ...)
          end
          if ok and tonumber(value) and tonumber(value) > 0 then return value end
          return 1101002
        end
        activityClass.CheckFirstChargeData = function(self, ...)
          if type(originalCheckFirstChargeData) == "function" then
            local ok, value = pcall(originalCheckFirstChargeData, self, ...)
            if ok then return value end
          end
          return true
        end
        activityClass.GetFirstChargeRewards = function(self, ...)
          if type(originalGetFirstChargeRewards) == "function" then
            local result = table.pack(pcall(originalGetFirstChargeRewards, self, ...))
            if result[1] then return table.unpack(result, 2, result.n) end
          end
          return 2015, {}
        end

        local function monthGroup(pid)
          pid = tonumber(pid) or 0
          if pid == 501001 or pid == 501002 then return 501 end
          if pid == 502001 or pid == 502002 then return 502 end
          if pid == 503001 then return 503 end
          return 0
        end
        local function monthArt(pid)
          local group = monthGroup(pid)
          if group == 501 then return "zgame/shop/shop_monthcard_summon_bg_01_new_all.png" end
          if group == 502 then return "zgame/shop/shop_monthcard_diamond_bg_01_all.png" end
          if group == 503 then return "zgame/shop/shop_monthcard_stamina_bg_01_new_all.png" end
          return ""
        end
        local function monthRewardId(pid)
          local group = monthGroup(pid)
          if group == 501 then return 8 end
          if group == 503 then return 3 end
          return 4
        end
        local function monthProduct(pid)
          local p = nil
          pcall(function() p = mtShopData():GetShopProductData(tonumber(pid) or 0) end)
          return p
        end
        local originalGetClientClientParamLua = activityClass.GetClientClientParamLua
        activityClass.GetClientClientParamLua = function(self, pid, ...)
          if monthGroup(pid) == 0 and type(originalGetClientClientParamLua) == "function" then
            return originalGetClientClientParamLua(self, pid, ...)
          end
          return {
            sTitle = "", sBuyGet = "", sDrawRewardPerDay = "",
            sBgPath = monthArt(pid), sTotalCanBuy = "", sTotal = "",
            sContinueTime = "", sRewardTotal = "", sRewardTotal2 = "",
            sBuyLimitDesc = "",
          }
        end
        activityClass.GetDiamondCardBuyRewardId = function(self, pid, index)
          return monthRewardId(pid)
        end
        activityClass.GetDiamondCardDayRewardId = function(self, pid, index)
          return monthRewardId(pid)
        end
        activityClass.GetDiamondCardBuyRewardNum = function(self, pid, index)
          local group = monthGroup(pid)
          if group == 501 then return 1 end
          if group == 503 then return 200 end
          return 300
        end
        activityClass.GetDiamondCardDayRewardNum = function(self, pid, index)
          local group = monthGroup(pid)
          if group == 501 then return 1 end
          if group == 503 then return 100 end
          return 100
        end
        activityClass.GetMonthCardRewardNum = function() return 1 end
        activityClass.DiamondCardLeftDay = function(self, pid)
          local p = monthProduct(pid)
          return type(p) == "table" and (tonumber(p.BuyNum) or 0) > 0 and 30 or 0
        end
        activityClass.CanDiamondCardGetRewardToday = function() return false end
        activityClass.CanBuyDiamondCard = function(self, pid)
          local p = monthProduct(pid)
          if type(p) ~= "table" then return false end
          local limit = tonumber(p.LimitNum) or 0
          return limit <= 0 or (tonumber(p.BuyNum) or 0) < limit
        end
        activityClass.GetDiamondCardCantBuyExceedMaxDay = function() return 0 end
        activityClass.DiamondCardParesLang = function(self, text, pid)
          return type(text) == "string" and text or ""
        end
      end

      -- The captured activity response has no monthly-card client parameters.
      -- Keep the compatibility data scoped to this panel: its original methods
      -- run synchronously, and every activity method is restored before return.
      if not rawget(_G, "__WOR_OFFLINE_MONTH_CARD_PANEL_PATCHED") then
        local okMonth, monthErr = pcall(function()
          if type(activityClass) ~= "table" then
            error("ActivityData class unavailable")
          end

          local panel = require("UI/Widgets/Shop/Panel_MonthlyCardBuy")
          if type(panel) ~= "table" or type(panel._RefreshDesc) ~= "function"
             or type(panel._OnBtnHelperClick) ~= "function" then
            error("Panel_MonthlyCardBuy unavailable")
          end

          local function monthGroup(value)
            local pid = tonumber(value)
            if not pid and type(value) == "table" then
              pid = tonumber(value.Id or value.ActivityId or value.iActivityId or
                             value.ProductId or value.iProductId)
            end
            if pid == 501001 or pid == 501002 or pid == 2023120129 then return 501 end
            if pid == 502001 or pid == 502002 or pid == 2506262001 then return 502 end
            if pid == 503001 or pid == 2023120131 then return 503 end
            return 0
          end

          local function monthPid(value)
            local pid = tonumber(value)
            if not pid and type(value) == "table" then
              pid = tonumber(value.ProductId or value.iProductId or value.Id)
            end
            local group = monthGroup(pid or value)
            if group == 501 and pid ~= 501001 and pid ~= 501002 then return 501001 end
            if group == 502 and pid ~= 502001 and pid ~= 502002 then return 502001 end
            if group == 503 and pid ~= 503001 then return 503001 end
            return pid or 0
          end

          local function monthArt(value)
            local group = monthGroup(value)
            if group == 501 then return "zgame/shop/shop_monthcard_summon_bg_01_new_all.png" end
            if group == 502 then return "zgame/shop/shop_monthcard_diamond_bg_01_all.png" end
            if group == 503 then return "zgame/shop/shop_monthcard_stamina_bg_01_new_all.png" end
            return ""
          end

          local monthArtBundles = {
            [501] = {
              file = "shop_monthcard_summon_bg_01_new_all_windows.unity3d",
              asset = "assets/art/tmp/shop_monthcard_summon_bg_01_new_all.png",
            },
            [502] = {
              file = "shop_monthcard_diamond_bg_01_all_windows.unity3d",
              asset = "assets/art/tmp/shop_monthcard_diamond_bg_01_all.png",
            },
            [503] = {
              file = "shop_monthcard_stamina_bg_01_new_all_windows.unity3d",
              asset = "assets/art/tmp/shop_monthcard_stamina_bg_01_new_all.png",
            },
          }
          local loadedMonthArt = {}

          local function applyLocalMonthArt(image, value)
            if image == nil then return false end
            local group = monthGroup(value)
            local spec = monthArtBundles[group]
            if spec == nil then return false end

            local ok, result = pcall(function()
              local entry = loadedMonthArt[group]
              local portable = rawget(_G, "__WOR_MALL_NATIVE_ART")
              if entry == nil and portable and
                 type(portable.spriteForBundle) == "function" then
                entry = portable.spriteForBundle(spec.file)
                if entry then loadedMonthArt[group] = entry end
              end
              if entry == nil then
                local root = tostring(CS.UnityEngine.Application.persistentDataPath)
                local path = root .. "/cacheimages/" .. spec.file
                if not CS.System.IO.File.Exists(path) then
                  error("missing month card art: " .. spec.file)
                end
                local bundle = CS.UnityEngine.AssetBundle.LoadFromFile(path)
                if bundle == nil then error("unable to load " .. path) end
                local sprite = bundle:LoadAsset(
                  spec.asset, typeof(CS.UnityEngine.Sprite))
                if sprite == nil then error("sprite missing: " .. spec.asset) end
                entry = { bundle = bundle, sprite = sprite, path = path }
                loadedMonthArt[group] = entry
              end
              image.sprite = entry.sprite
              image.enabled = true
              return entry.path
            end)

            _G.__WOR_OFFLINE_MONTH_CARD_ART_GROUP = group
            _G.__WOR_OFFLINE_MONTH_CARD_ART_OK = ok and result ~= nil
            if ok then
              _G.__WOR_OFFLINE_MONTH_CARD_ART_PATH = tostring(result)
              _G.__WOR_OFFLINE_MONTH_CARD_ART_ERROR = nil
              return true
            end
            _G.__WOR_OFFLINE_MONTH_CARD_ART_ERROR = tostring(result):sub(1, 500)
            return false
          end

          local function monthRewardId(value, index)
            local group = monthGroup(value)
            if group == 501 then return 8 end
            if group == 502 then return 4 end
            if group == 503 then return tonumber(index) == 2 and 17 or 3 end
            return 0
          end

          local function monthBuyReward(value, index)
            local group = monthGroup(value)
            if group == 501 then return 10 end
            if group == 502 then return 500 end
            if group == 503 then return tonumber(index) == 2 and 30 or 600 end
            return 0
          end

          local function monthDayReward(value, index)
            local group = monthGroup(value)
            if group == 501 then return 1 end
            if group == 502 then return 80 end
            if group == 503 then return tonumber(index) == 2 and 20 or 300 end
            return 0
          end

          local function monthTitle(value)
            local group = monthGroup(value)
            if group == 501 then return "召唤月卡" end
            if group == 502 then return "钻石月卡" end
            if group == 503 then return "体力月卡" end
            return ""
          end

          local function monthParams(value)
            local group = monthGroup(value)
            if group == 0 then return nil end
            local desc = ""
            local total1 = ""
            local total2 = nil
            if group == 501 then
              total1 = "30"
              desc = [[<color="#873e24">召唤月卡介绍</color>
每次购买召唤月卡，可<color="#1e8852">立即获得{num1}稀有召唤水晶</color>与为期<color="#1e8852">30天</color>的月卡生效时间。
生效时间内，<color="#1e8852">每日登录可领取{num2}稀有召唤水晶</color>。(游戏时间每日0时刷新）

<color="#873e24">一次性优惠购买活动</color>
活动期内，在月卡界面首次购买月卡时，享受额外折扣。

<color="#873e24">注意事项</color>
玩家在召唤月卡生效期间如因未登录游戏导致没有领取到的奖励，将不会返还。]]
            elseif group == 502 then
              total1 = "2400"
              desc = [[<color="#873e24">钻石月卡介绍</color>
每次购买钻石月卡，可<color="#1e8852">立即获得{num1}钻石</color>与为期<color="#1e8852">30天</color>的月卡生效时间。
生效时间内，<color="#1e8852">每日登录可领取{num2}钻石</color>。(游戏时间每日0时刷新）

<color="#873e24">一次性优惠购买活动</color>
活动期内，在月卡界面首次购买月卡时，享受额外折扣。

<color="#873e24">注意事项</color>
玩家在钻石月卡生效期间如因未登录游戏导致没有领取到的奖励，将不会返还。]]
            else
              total1 = "9000"
              total2 = "600"
              desc = [[<color="#873e24">体力月卡介绍</color>
每次购买体力月卡，可<color="#1e8852">立即获得{num1}体力和{num3}次自动战斗次数</color>，并获得<color="#1e8852">30天</color>的月卡生效时间。
生效时间内，<color="#1e8852">每日登录可领取{num2}体力和{num4}次自动战斗次数</color>。(游戏时间每日0时刷新）

<color="#873e24">注意事项</color>
玩家在体力月卡生效期间如因未登录游戏导致没有领取到的奖励，将不会返还。]]
            end
            return {
              sTitle = monthTitle(value),
              sBuyGet = "购买立即获得",
              sDrawRewardPerDay = "每日可领取",
              sBgPath = monthArt(value),
              sTotalCanBuy = "有效期内每日可领取奖励",
              sTotal = "30天总计可获",
              sContinueTime = "有效期30天",
              sRewardTotal = total1,
              sRewardTotal2 = total2,
              sBuyLimitDesc = "月卡剩余有效期过长，暂时无法继续购买",
              sDiamondCardDesc = desc,
            }
          end

          local function monthProduct(value)
            local product = nil
            pcall(function()
              product = mtShopData():GetShopProductData(monthPid(value))
            end)
            return product
          end

          local function monthState(value)
            local states = rawget(_G, "__WOR_MONTHLY_CARD_BOOTSTRAP")
            if type(states) ~= "table" then return nil end
            local state = states[monthGroup(value)]
            return type(state) == "table" and state or nil
          end

          local function monthServerNow()
            local now = nil
            pcall(function()
              now = tonumber(mtTimeData():GetServerTimeS())
            end)
            return now or os.time()
          end

          local monthProducts = {
            [501] = {501001, 501002},
            [502] = {502001, 502002},
            [503] = {503001},
          }

          local function monthLivePurchaseCount(value)
            local total = 0
            for _, pid in ipairs(monthProducts[monthGroup(value)] or {}) do
              pcall(function()
                local product = mtShopData():GetShopProductData(pid)
                if type(product) == "table" then
                  total = total + math.max(0, tonumber(product.BuyNum) or 0)
                end
              end)
            end
            return total
          end

          local function monthEnd(value)
            local state = monthState(value)
            if state == nil then return 0 end
            local finish = tonumber(state["end"]) or 0
            -- The bootstrap is loaded at login.  A successful purchase in the
            -- same session refreshes BuyNum through Push_ShopItem; account for
            -- that delta until the next login reloads the persisted end time.
            local persisted = math.max(0, tonumber(state.purchases) or 0)
            local added = math.max(0, monthLivePurchaseCount(value) - persisted)
            return finish + added * 30 * 86400
          end

          local function monthLeftDays(value)
            local remaining = monthEnd(value) - monthServerNow()
            if remaining <= 0 then return 0 end
            return math.ceil(remaining / 86400)
          end

          local function monthDayKey()
            return "d:" .. os.date("%Y%m%d", monthServerNow())
          end

          local methodNames = {
            "GetClientClientParamLua",
            "GetDiamondCardBuyRewardId",
            "GetDiamondCardDayRewardId",
            "GetDiamondCardBuyRewardNum",
            "GetDiamondCardDayRewardNum",
            "GetMonthCardRewardNum",
            "DiamondCardLeftDay",
            "CanDiamondCardGetRewardToday",
            "CanBuyDiamondCard",
            "GetDiamondCardCantBuyExceedMaxDay",
            "DiamondCardParesLang",
          }

          local function withMonthCardActivity(fn, ...)
            local originals = {}
            for _, name in ipairs(methodNames) do
              originals[name] = activityClass[name]
            end

            local function fallback(name, self, value, ...)
              local original = originals[name]
              if type(original) == "function" then
                return original(self, value, ...)
              end
            end

            activityClass.GetClientClientParamLua = function(self, value, ...)
              local params = monthParams(value)
              if params then return params end
              return fallback("GetClientClientParamLua", self, value, ...)
            end
            activityClass.GetDiamondCardBuyRewardId = function(self, value, index, ...)
              if monthGroup(value) ~= 0 then return monthRewardId(value, index) end
              return fallback("GetDiamondCardBuyRewardId", self, value, index, ...)
            end
            activityClass.GetDiamondCardDayRewardId = function(self, value, index, ...)
              if monthGroup(value) ~= 0 then return monthRewardId(value, index) end
              return fallback("GetDiamondCardDayRewardId", self, value, index, ...)
            end
            activityClass.GetDiamondCardBuyRewardNum = function(self, value, index, ...)
              if monthGroup(value) ~= 0 then return monthBuyReward(value, index) end
              return fallback("GetDiamondCardBuyRewardNum", self, value, index, ...)
            end
            activityClass.GetDiamondCardDayRewardNum = function(self, value, index, ...)
              if monthGroup(value) ~= 0 then return monthDayReward(value, index) end
              return fallback("GetDiamondCardDayRewardNum", self, value, index, ...)
            end
            activityClass.GetMonthCardRewardNum = function(self, value, ...)
              local group = monthGroup(value)
              if group ~= 0 then return group == 503 and 2 or 1 end
              return fallback("GetMonthCardRewardNum", self, value, ...)
            end
            activityClass.DiamondCardLeftDay = function(self, value, ...)
              if monthGroup(value) ~= 0 then
                return monthLeftDays(value)
              end
              return fallback("DiamondCardLeftDay", self, value, ...)
            end
            activityClass.CanDiamondCardGetRewardToday = function(self, value, ...)
              if monthGroup(value) ~= 0 then
                local state = monthState(value)
                return monthLeftDays(value) > 0 and state ~= nil and
                       state.last_claim_day ~= monthDayKey()
              end
              return fallback("CanDiamondCardGetRewardToday", self, value, ...)
            end
            activityClass.CanBuyDiamondCard = function(self, value, ...)
              if monthGroup(value) ~= 0 then
                local product = monthProduct(value)
                if type(product) ~= "table" then return false end
                local limit = tonumber(product.LimitNum) or 0
                return limit <= 0 or (tonumber(product.BuyNum) or 0) < limit
              end
              return fallback("CanBuyDiamondCard", self, value, ...)
            end
            activityClass.GetDiamondCardCantBuyExceedMaxDay = function(self, value, ...)
              if monthGroup(value) ~= 0 then return 0 end
              return fallback("GetDiamondCardCantBuyExceedMaxDay", self, value, ...)
            end
            activityClass.DiamondCardParesLang = function(self, text, value, ...)
              if monthGroup(value) ~= 0 then
                if type(text) ~= "string" then return "" end
                text = string.gsub(text, "{num1}", tostring(monthBuyReward(value, 1)))
                text = string.gsub(text, "{num2}", tostring(monthDayReward(value, 1)))
                text = string.gsub(text, "{num3}", tostring(monthBuyReward(value, 2)))
                text = string.gsub(text, "{num4}", tostring(monthDayReward(value, 2)))
                return text
              end
              return fallback("DiamondCardParesLang", self, text, value, ...)
            end

            local result = table.pack(pcall(fn, ...))
            for _, name in ipairs(methodNames) do
              activityClass[name] = originals[name]
            end
            if not result[1] then error(result[2]) end
            return table.unpack(result, 2, result.n)
          end

          local function setText(widget, value)
            if widget ~= nil then widget.text = tostring(value or "") end
          end

          local function applyMonthCardView(self)
            if type(self) ~= "table" or type(self.m_CurrentProduct) ~= "table" then
              return false
            end
            local pid = self.m_CurrentProduct.Id
            local group = monthGroup(pid)
            if group == 0 then return false end

            local params = monthParams(pid)
            self.m_ClinetParamLua = params
            setText(self.m_Name_Text, params.sTitle)
            setText(self.m_CurrentGetTips_Text, params.sBuyGet)
            setText(self.m_DailyGetTips_Text, params.sDrawRewardPerDay)
            setText(self.m_HelpTips_Text, params.sTotalCanBuy)
            setText(self.m_RewardDesc2_Text, params.sTotal)
            setText(self.m_RewardDesc_Text, params.sContinueTime)
            setText(self.m_RewardDiamond1_Text, params.sRewardTotal)
            setText(self.m_RewardDiamond2_Text, params.sRewardTotal2)

            local count = group == 503 and 2 or 1
            for i = 1, count do
              setText(self[string.format("m_CurrentGetNum%d_Text", i)],
                      monthBuyReward(pid, i))
              setText(self[string.format("m_DailyGetNum%d_Text", i)],
                      monthDayReward(pid, i))
            end

            if self.m_cardBg_Image ~= nil and
               not applyLocalMonthArt(self.m_cardBg_Image, pid) and
               type(UIUtil) == "table" and type(UIUtil.SetImage) == "function" then
              UIUtil.SetImage(self.m_cardBg_Image, params.sBgPath, nil, true)
            end
            _G.__WOR_OFFLINE_MONTH_CARD_LAST_PID = tonumber(pid)
            _G.__WOR_OFFLINE_MONTH_CARD_LAST_VIEW_OK = true
            return true
          end

          local originalRefreshDesc = panel._RefreshDesc
          local originalHelperClick = panel._OnBtnHelperClick
          local originalPurchaseClicked = panel.OnPurchaseClicked
          _G.__WOR_OFFLINE_MONTH_CARD_REFRESH_ORIG = originalRefreshDesc
          _G.__WOR_OFFLINE_MONTH_CARD_HELP_ORIG = originalHelperClick
          _G.__WOR_OFFLINE_MONTH_CARD_PURCHASE_ORIG = originalPurchaseClicked

          panel._RefreshDesc = function(self, ...)
            _G.__WOR_OFFLINE_MONTH_CARD_REFRESH_HITS =
              (rawget(_G, "__WOR_OFFLINE_MONTH_CARD_REFRESH_HITS") or 0) + 1
            local result = table.pack(pcall(withMonthCardActivity,
                                             originalRefreshDesc, self, ...))
            local viewOk, viewErr = pcall(applyMonthCardView, self)
            if not viewOk then
              _G.__WOR_OFFLINE_MONTH_CARD_LAST_VIEW_OK = false
              _G.__WOR_OFFLINE_MONTH_CARD_LAST_VIEW_ERROR =
                tostring(viewErr):sub(1, 500)
            end
            if not result[1] then
              _G.__WOR_OFFLINE_MONTH_CARD_LAST_REFRESH_ERROR =
                tostring(result[2]):sub(1, 500)
              local pid = type(self) == "table" and
                          type(self.m_CurrentProduct) == "table" and
                          self.m_CurrentProduct.Id or 0
              if monthGroup(pid) == 0 then error(result[2]) end
              return
            end
            return table.unpack(result, 2, result.n)
          end
          panel._OnBtnHelperClick = function(self, ...)
            return withMonthCardActivity(originalHelperClick, self, ...)
          end
          if type(originalPurchaseClicked) == "function" then
            panel.OnPurchaseClicked = function(self, ...)
              return withMonthCardActivity(originalPurchaseClicked, self, ...)
            end
          end

          _G.__WOR_OFFLINE_MONTH_CARD_PANEL_PATCHED = true
        end)
        if not okMonth then
          _G.__WOR_OFFLINE_MONTH_CARD_PANEL_ERROR =
            tostring(monthErr):sub(1, 500)
        end
      end

      _G.__WOR_OFFLINE_SHOP_COMPAT_PATCHED = true
    end)
    if not okCompat then
      _G.__WOR_OFFLINE_SHOP_COMPAT_ERROR = tostring(compatErr):sub(1, 500)
    end
  end
end

-- ============================================================
-- 经验加成详情窗状态刷新修复
--
-- 原版仅在 m_Active.activeSelf=true 时重新检查 Buff。若窗口打开期间收到
-- 购买更新并曾短暂进入未激活分支，后续即使 PlayerData 已恢复有效 Buff，
-- 窗口也不会再调用 _RefreshBuffState，永久停在“未激活”。
-- _RefreshBuffTime 已在原版中将毫秒除以 1000，因此不改倒计时算法。
-- ============================================================
if not rawget(_G, "__WOR_EXP_BUFF_TIPS_REFRESH_PATCHED") then
  local okExpTips, expTipsErr = pcall(function()
    local form = require("UI/Form_AdditionTips")
    if type(form) ~= "table" or type(form._RefreshBuffState) ~= "function" then
      error("Form_AdditionTips unavailable")
    end
    form.OnUpdateBySecond = function(self, dt)
      if self ~= nil then self:_RefreshBuffState() end
    end
    _G.__WOR_EXP_BUFF_TIPS_REFRESH_PATCHED = true
  end)
  if not okExpTips then
    _G.__WOR_EXP_BUFF_TIPS_REFRESH_PATCH_ERROR =
      tostring(expTipsErr):sub(1, 300)
  end
end

if not rawget(_G, "__WOR_EXP_BUFF_DURATION_UNIT_PATCHED") then
  local okExpUnit, expUnitErr = pcall(function()
    local player = mtPlayerData()
    local mt = type(player) == "table" and getmetatable(player) or nil
    local class = type(mt) == "table" and mt.__index or nil
    if type(class) ~= "table" or type(class.CheckBuffState) ~= "function" then
      error("PlayerData CheckBuffState unavailable")
    end

    local original = class.CheckBuffState
    class.CheckBuffState = function(self, buffId, ...)
      if (tonumber(buffId) == 1 or tonumber(buffId) == 2) and
         type(self.m_PlayerBuffs) == "table" then
        local now = mtTimeData():GetServerTimeMS()
        for _, buff in ipairs(self.m_PlayerBuffs) do
          if tonumber(buff.iBuffId) == tonumber(buffId) then
            -- The protocol layer stores both values in milliseconds. The
            -- stock method multiplies iCalculateParam by 1000 again, turning
            -- a 5.9-day boost into roughly 5900 days.
            local remaining = (tonumber(buff.iLastTriggerTime) or 0) +
                              (tonumber(buff.iCalculateParam) or 0) - now
            return remaining > 0, math.max(0, remaining)
          end
        end
        return false, 0
      end
      return original(self, buffId, ...)
    end
    _G.__WOR_EXP_BUFF_DURATION_UNIT_PATCHED = true
  end)
  if not okExpUnit then
    _G.__WOR_EXP_BUFF_DURATION_UNIT_PATCH_ERROR =
      tostring(expUnitErr):sub(1, 300)
  end
end

-- ============================================================
-- 领主技能说明窗：内容回填 + 可靠关闭
--
-- 1.6.39 的 CData_HeroFactionKingSkill.m_SkillID 是 0 下标数组，原窗体
-- 把整张表直接传给 CData_Skill，导致名称和说明为空。除兼容全局查询外，
-- RefreshView 后再按英雄配置回填一次，避免战斗内入口仍拿到空说明。关闭
-- 控件是 SubPrefabHolder，真实 Button 在运行时子节点中，必须绑定子按钮。
-- ============================================================
if not rawget(_G, "__WOR_LORD_EXPLAIN_PATCHED") then
  local okLordExplain, lordExplainErr = pcall(function()
    local function firstArrayValue(value)
      if type(value) == "table" then
        return value[0] or value[1]
      end
      return value
    end

    local function readLordValue(value, key)
      local kind = type(value)
      if kind ~= "table" and kind ~= "userdata" then return nil end
      local ok, result = pcall(function() return value[key] end)
      return ok and result or nil
    end

    local function validLordHeroCfg(cfg)
      if type(cfg) ~= "table" then return false end
      if type(cfg.GetError) == "function" then
        local ok, hasError = pcall(cfg.GetError, cfg)
        if ok and hasError then return false end
      end
      return tonumber(cfg.m_ID) ~= nil and
             tonumber(firstArrayValue(cfg.m_FactionKingSkillList)) ~= nil
    end

    local function resolveLordHeroId(lordHeroId)
      local heroData = mtHeroData()

      local function tryCandidate(candidate)
        candidate = tonumber(candidate)
        if not candidate then return nil, nil end
        local okCfg, cfg = pcall(heroData.GetHeroCfg, heroData, candidate)
        if okCfg and validLordHeroCfg(cfg) then
          return candidate, cfg
        end
        local okHero, hero = pcall(
          heroData.GetCharactorByUid, heroData, candidate)
        local baseId = okHero and hero and tonumber(hero.iBaseId) or nil
        if baseId then
          local okBaseCfg, baseCfg = pcall(
            heroData.GetHeroCfg, heroData, baseId)
          if okBaseCfg and validLordHeroCfg(baseCfg) then
            return baseId, baseCfg
          end
        end
        return nil, nil
      end

      local resolvedId, cfg = tryCandidate(lordHeroId)
      if resolvedId then return resolvedId, cfg end

      local fields = {
        "iBaseId", "m_BaseId", "baseId", "BaseId",
        "iHeroId", "m_HeroId", "heroId", "HeroId",
        "iConfigId", "m_ConfigId", "configId", "ConfigId",
        "iTemplateId", "m_TemplateId", "templateId", "TemplateId",
        "m_ID", "iID", "id", "ID", "iUid", "uid", "Uid"
      }
      for _, key in ipairs(fields) do
        resolvedId, cfg = tryCandidate(readLordValue(lordHeroId, key))
        if resolvedId then return resolvedId, cfg end
      end

      local getters = {
        "GetBaseId", "GetHeroId", "GetConfigId", "GetTemplateId",
        "GetID", "GetId", "GetUid"
      }
      for _, key in ipairs(getters) do
        local getter = readLordValue(lordHeroId, key)
        if type(getter) == "function" then
          local ok, candidate = pcall(getter, lordHeroId)
          if ok then
            resolvedId, cfg = tryCandidate(candidate)
            if resolvedId then return resolvedId, cfg end
          end
        end
      end
      return lordHeroId, nil
    end

    local skillAgent = CData_Skill
    if type(skillAgent) ~= "table" or
       type(skillAgent.GetValue_ByIDAndSkillLevel) ~= "function" then
      error("CData_Skill lookup unavailable")
    end

    _G.__WOR_LORD_SKILL_LOOKUP_ORIG =
      skillAgent.GetValue_ByIDAndSkillLevel
    skillAgent.GetValue_ByIDAndSkillLevel = function(self, skillId, level)
      skillId = firstArrayValue(skillId)
      return _G.__WOR_LORD_SKILL_LOOKUP_ORIG(self, skillId, level)
    end

    local form = require("UI/Form_LordCampExplain")
    if type(form) ~= "table" then
      error("Form_LordCampExplain unavailable")
    end

    -- 该模块使用独立 _ENV；阵营查询、描述替换和图集常量并非 _G 字段。
    local formEnv = _G
    if type(form.RefreshView) == "function" and
       debug and type(debug.getupvalue) == "function" then
      local upvalueName, upvalue = debug.getupvalue(form.RefreshView, 1)
      if upvalueName == "_ENV" and type(upvalue) == "table" then
        formEnv = upvalue
      end
    end

    if type(form.SetInitParam) == "function" then
      _G.__WOR_LORD_EXPLAIN_INIT_ORIG = form.SetInitParam
      form.SetInitParam = function(self, lordHeroId, ...)
        local extra = table.pack(...)
        _G.__WOR_LORD_EXPLAIN_LAST_RAW_TYPE = type(lordHeroId)
        _G.__WOR_LORD_EXPLAIN_LAST_RAW_VALUE = tostring(lordHeroId)
        _G.__WOR_LORD_EXPLAIN_LAST_RAW_OBJECT = lordHeroId
        _G.__WOR_LORD_EXPLAIN_LAST_EXTRA = {}
        for index = 1, extra.n do
          _G.__WOR_LORD_EXPLAIN_LAST_EXTRA[index] =
            type(extra[index]) .. ":" .. tostring(extra[index])
        end
        local resolvedId, resolvedCfg = resolveLordHeroId(lordHeroId)
        local resolvedSource = 1
        if not resolvedCfg then
          for index = 1, extra.n do
            local candidateId, candidateCfg =
              resolveLordHeroId(extra[index])
            if candidateCfg then
              resolvedId = candidateId
              resolvedCfg = candidateCfg
              resolvedSource = index + 1
              break
            end
          end
        end
        _G.__WOR_LORD_EXPLAIN_LAST_RESOLVED_ID = resolvedId
        _G.__WOR_LORD_EXPLAIN_LAST_RESOLVED_SOURCE = resolvedSource
        local result = table.pack(_G.__WOR_LORD_EXPLAIN_INIT_ORIG(
          self, resolvedId, table.unpack(extra, 1, extra.n)))
        -- 战斗 HUD 可能复用已初始化窗体，参数会晚于 AfterInit 到达。
        if self.m_lordCampName_Text ~= nil and
           type(self.RefreshView) == "function" then
          pcall(self.RefreshView, self)
        end
        return table.unpack(result, 1, result.n)
      end
    end

    local function refreshLordExplain(self)
      local lordHeroId, heroCfg = resolveLordHeroId(self.m_lordHeroId)
      _G.__WOR_LORD_EXPLAIN_LAST_REFRESH_ID = self.m_lordHeroId
      _G.__WOR_LORD_EXPLAIN_LAST_REFRESH_RESOLVED_ID = lordHeroId
      if not heroCfg or heroCfg == false then
        error("lord hero config unavailable: " .. tostring(lordHeroId))
      end
      self.m_lordHeroId = lordHeroId

      local factionSkillId = firstArrayValue(
        heroCfg.m_FactionKingSkillList)
      local factionSkillCfg =
        CData_HeroFactionKingSkill:
          GetValue_ByFactionKingSkillAndLevel(factionSkillId, 1)
      if not factionSkillCfg or factionSkillCfg == false then
        error("lord faction skill config unavailable")
      end

      local skillId = firstArrayValue(factionSkillCfg.m_SkillID)
      local skillCfg = CData_Skill:
        GetValue_ByIDAndSkillLevel(skillId, 1)
      if not skillCfg or skillCfg == false then
        error("lord skill config unavailable: " .. tostring(skillId))
      end

      if self.m_lordCampName_Text ~= nil then
        self.m_lordCampName_Text.text = factionSkillCfg.m_mName or ""
      end

      local skillDesMatchReplace =
        rawget(_G, "SkillDesMatchReplace") or
        formEnv.SkillDesMatchReplace
      if type(skillDesMatchReplace) ~= "function" then
        error("SkillDesMatchReplace unavailable")
      end
      local skillText = skillDesMatchReplace(
        skillCfg.m_ID, skillCfg.m_mSkillSimpleDesc or "", 1) or ""
      local skillTexts = string.split(skillText, "\n") or {}
      for index = 1, 3 do
        local detail = self["m_leaderDetail" .. tostring(index)]
        local detailText =
          self["m_leaderDetail" .. tostring(index) .. "_Text"]
        local text = skillTexts[index]
        local visible = type(text) == "string" and text ~= ""
        if detail ~= nil then detail:SetActive(visible) end
        if detailText ~= nil then detailText.text = text or "" end
      end

    end

    if type(form.RefreshView) == "function" then
      _G.__WOR_LORD_EXPLAIN_REFRESH_ORIG = form.RefreshView
      form.RefreshView = function(self, ...)
        local originalResult = table.pack(pcall(
          _G.__WOR_LORD_EXPLAIN_REFRESH_ORIG, self, ...))
        local okRefresh, refreshErr = pcall(refreshLordExplain, self)
        if not okRefresh then
          _G.__WOR_LORD_EXPLAIN_REFRESH_ERROR =
            tostring(refreshErr):sub(1, 500)
        else
          _G.__WOR_LORD_EXPLAIN_REFRESH_ERROR = nil
        end
        if not originalResult[1] and not okRefresh then
          error(originalResult[2])
        end
        return table.unpack(originalResult, 2, originalResult.n)
      end
    end

    local function bindLordExplainClose(self, holder, handlerField)
      if holder == nil then return false end
      holder:SetActive(true)
      local button = holder:GetComponentInChildren(
        typeof(CS.UnityEngine.UI.Button), true)
      if button == nil then return false end
      button.enabled = true
      button.interactable = true
      if button.targetGraphic ~= nil then
        button.targetGraphic.raycastTarget = true
      end
      local luaHandler = function()
        pcall(function() self:Hide() end)
        pcall(CloseUI, UIDefines.ID_FORM_LORDCAMPEXPLAIN)
      end
      self[handlerField .. "Lua"] = luaHandler
      self[handlerField] = CS.UnityEngine.Events.UnityAction(luaHandler)
      button.onClick:AddListener(self[handlerField])
      return true
    end

    if type(form.AfterInit) == "function" then
      _G.__WOR_LORD_EXPLAIN_AFTER_INIT_ORIG = form.AfterInit
      form.AfterInit = function(self, ...)
        local result = table.pack(
          _G.__WOR_LORD_EXPLAIN_AFTER_INIT_ORIG(self, ...))
        local okClose, closeBound = pcall(
          bindLordExplainClose, self, self.m_Close,
          "__worLordExplainCloseHandler")
        local okBackground, backgroundBound = pcall(
          bindLordExplainClose, self, self.m_Click2Close,
          "__worLordExplainBackgroundHandler")
        self.__worLordExplainCloseBound =
          okClose and closeBound and okBackground and backgroundBound
        if self.m_BlurBack ~= nil then
          pcall(function() self.m_BlurBack:SetActive(true) end)
        end
        -- 资源异步加载时 OnActive 可能先于子控件绑定；控件就绪后补刷一次。
        if type(self.RefreshView) == "function" then
          pcall(self.RefreshView, self)
        end
        return table.unpack(result, 1, result.n)
      end
    end

    _G.__WOR_LORD_EXPLAIN_PATCHED = true
  end)
  if not okLordExplain then
    _G.__WOR_LORD_EXPLAIN_PATCH_ERROR =
      tostring(lordExplainErr):sub(1, 500)
  end
end

-- ============================================================
-- 关卡扫荡解锁门槛修复
--
-- 本客户端资源表把 iSweepStartTime 错配成 1003012（N3-12），导致已经
-- 通关正确解锁关 1002004（N2-4）的账号仍看不到扫荡。只覆盖这一项配置，
-- 后续 BackBattleHelp 仍会调用 IsStagePass(1002004)，不会提前解锁新档。
-- ============================================================
if not rawget(_G, "__WOR_SWEEP_UNLOCK_PATCHED") then
  local okSweepUnlock, sweepUnlockErr = pcall(function()
    local commonConfig = rawget(_G, "CData_CommonConfig")
    if type(commonConfig) ~= "table" or
       type(commonConfig.GetValue_ByConfig) ~= "function" then
      error("CData_CommonConfig.GetValue_ByConfig unavailable")
    end

    _G.__WOR_SWEEP_CONFIG_GET_ORIG = commonConfig.GetValue_ByConfig
    commonConfig.GetValue_ByConfig = function(...)
      local args = table.pack(...)
      local key = args[1]
      if type(key) ~= "string" and args.n >= 2 then
        key = args[2]
      end
      if key == "iSweepStartTime" then
        local values = table.pack(
          _G.__WOR_SWEEP_CONFIG_GET_ORIG(
            table.unpack(args, 1, args.n)))
        local value = values[1]
        if type(value) == "table" then
          -- GetValue_ByConfig normally returns a config row and callers read
          -- row.m_Paramter. Keep every other field through __index.
          values[1] = setmetatable({m_Paramter = "1002004"},
                                   {__index = value})
        elseif type(value) == "string" then
          values[1] = "1002004"
        else
          values[1] = 1002004
        end
        return table.unpack(values, 1, values.n)
      end
      return _G.__WOR_SWEEP_CONFIG_GET_ORIG(
        table.unpack(args, 1, args.n))
    end

    _G.__WOR_SWEEP_UNLOCK_STAGE = 1002004
    _G.__WOR_SWEEP_UNLOCK_PATCHED = true
  end)
  if not okSweepUnlock then
    _G.__WOR_SWEEP_UNLOCK_PATCH_ERROR =
      tostring(sweepUnlockErr):sub(1, 500)
  end
end

return 'PATCH_OK'"""


def ps(cmd):
    subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                   capture_output=True, encoding="utf-8", errors="replace")


def gallery_rotation_patch():
    with io.open(os.path.join(TOOLS, 'gallery_rotation.json'), encoding='utf-8') as handle:
        config = json.load(handle)
    if config.get('revision') != 1 or type(config.get('enabled')) is not bool:
        raise ValueError('Invalid Gallery rotation configuration')
    for key in ('anchor', 'periodSeconds', 'issueBase'):
        if type(config.get(key)) is not int or config[key] <= 0:
            raise ValueError('Invalid Gallery rotation field: '+key)
    templates = config.get('templates')
    if not isinstance(templates, list) or not templates or any(type(v) is not int or v <= 0 for v in templates):
        raise ValueError('Invalid Gallery rotation templates')
    with io.open(os.path.join(TOOLS, 'gallery_rotation_patch.lua'), encoding='utf-8') as handle:
        source = handle.read()
    return ('_G.__WOR_GALLERY_ROTATION_CONFIG={enabled=%s,anchor=%d,periodSeconds=%d,issueBase=%d,templates={%s}}\n' %
            (str(config['enabled']).lower(), config['anchor'], config['periodSeconds'],
             config['issueBase'], ','.join(str(v) for v in templates))) + source


def bossbook_rotation_patch():
    with io.open(os.path.join(TOOLS, 'bossbook_rotation.json'), encoding='utf-8') as handle:
        config = json.load(handle)
    if config.get('revision') != 1:
        raise ValueError('Invalid boss book rotation')
    for key in ('anchor', 'periodSeconds', 'normalBase', 'hardBase'):
        if type(config.get(key)) is not int or config[key] <= 0:
            raise ValueError('Invalid boss book rotation field: '+key)
    for key in ('normalTemplates', 'hardTemplates'):
        if not config.get(key) or any(type(v) is not int or v <= 0 for v in config[key]):
            raise ValueError('Invalid boss book rotation templates')
    fields = ['%s=%d' % (k, config[k]) for k in ('anchor','periodSeconds','normalBase','hardBase')]
    fields += ['%s={%s}' % (k, ','.join(str(v) for v in config[k]))
               for k in ('normalTemplates','hardTemplates')]
    with io.open(os.path.join(TOOLS, 'bossbook_rotation_patch.lua'), encoding='utf-8') as handle:
        return '_G.__WOR_BOSSBOOK_ROTATION_CONFIG={' + ','.join(fields) + '}\n' + handle.read()


def mall_repair_patch():
    server = os.path.join(ROOT, 'WOR_Offline', 'server')
    if server not in sys.path:
        sys.path.insert(0, server)
    import shop_official
    import shop_sys
    rows = shop_official.data()['products']
    live = shop_official.live_product_ids()
    # LuaJIT 编译器对 table 构造器是递归下降：单个含几千个 [k]=v 的巨型字面量
    # 会耗尽 C 栈 -> `too many C levels (limit is 200)`，补丁 load() 失败、
    # 客户端卡在加载条。改成先建空表、再分批赋值，避开深递归。
    def _assignments(name, pairs_):
        lines = ['_G.%s={}' % name]
        lines.extend('_G.%s[%s]=%s' % (name, k, v) for k, v in pairs_)
        return '\n'.join(lines)
    predecessors = [('%d' % p['productId'], '%d' % p['preProduct'])
                    for p in rows if p['shelfId'] == 1599 and p['preProduct']]
    published = [('%d' % p['productId'], 'true') for p in rows
                 if p['productId'] in live or p['productId'] in shop_sys.COMPAT_PRODUCT_IDS
                 or shop_sys.is_safe_gift_product(p)]
    with io.open(os.path.join(TOOLS, 'mall_repair_patch.lua'), encoding='utf-8') as handle:
        return (_assignments('__WOR_MALL_PREDECESSORS', predecessors) + '\n'
                + _assignments('__WOR_MALL_PUBLISHED_PRODUCTS', published) + '\n'
                + handle.read())


def mall_native_offer_patch():
    with io.open(os.path.join(TOOLS, 'mall_native_offer_patch.lua'), encoding='utf-8') as handle:
        return handle.read()


def patch_with_shop_state():
    """Seed shop and monthly-card UI from the server's persistent save."""
    buy = {}
    monthly = {}
    save_path = os.environ.get("WOR_SAVE_PATH") or os.path.join(ROOT, "saves", "save.json")
    try:
        with io.open(save_path, encoding="utf-8") as handle:
            doc = json.load(handle)
        player = doc.get("player") if isinstance(doc, dict) else None
        shop = player.get("shop") if isinstance(player, dict) else None
        raw = shop.get("diamond_sku_buy") if isinstance(shop, dict) else None
        if isinstance(raw, dict):
            buy = {str(k): max(0, int(v or 0)) for k, v in raw.items()}
        raw_monthly = shop.get("monthly_cards") if isinstance(shop, dict) else None
        if isinstance(raw_monthly, dict):
            for key, value in raw_monthly.items():
                if str(key) not in ("501", "502", "503") or not isinstance(value, dict):
                    continue
                monthly[int(key)] = {
                    "begin": max(0, int(value.get("begin") or 0)),
                    "end": max(0, int(value.get("end") or 0)),
                    "purchases": max(0, int(value.get("purchases") or 0)),
                    "productId": max(0, int(value.get("productId") or 0)),
                    "last_claim_day": str(value.get("last_claim_day") or ""),
                }
    except (OSError, ValueError, TypeError):
        pass
    rows = ",".join("[%s]=%d" % (json.dumps(k), v)
                    for k, v in sorted(buy.items()))
    monthly_rows = ",".join(
        "[%d]={begin=%d,[\"end\"]=%d,purchases=%d,productId=%d,"
        "last_claim_day=%s}" % (
            key, value["begin"], value["end"], value["purchases"],
            value["productId"], json.dumps(value["last_claim_day"]))
        for key, value in sorted(monthly.items()))
    black_market_patch = ""
    try:
        with io.open(os.path.join(TOOLS, "black_market_equip_reward_patch.lua"),
                     encoding="utf-8") as handle:
            black_market_patch = handle.read()
    except OSError:
        pass
    patch = PATCH
    final_return = "return 'PATCH_OK'"
    # ★★ [2026-12-07 ★ 客户「卡 64%」的根因补丁，必须**最先**执行] ★★
    #   证据见 ctd_safe_patch.lua 头部（客户 dump 里的 Lua traceback：
    #   UIStatic.ShowUI -> mtCTDData -> require CTDData -> ctor -> SetMatchState 崩）。
    #   ShowUI 每次开界面都会调 mtCTDData():TryToBlockFormSquads()，
    #   所以要赶在任何一次 ShowUI 之前把这个桩立起来 —— 放在整段补丁的最前面。
    try:
        with io.open(os.path.join(TOOLS, "ctd_safe_patch.lua"),
                     encoding="utf-8") as handle:
            ctd_safe_patch = handle.read()
        if ctd_safe_patch.strip():
            patch = ctd_safe_patch + "\n" + patch
    except OSError:
        pass
    if black_market_patch and final_return in patch:
        patch = patch.rsplit(final_return, 1)[0] + black_market_patch + final_return
    with io.open(os.path.join(TOOLS, "battle_faction_tip_patch.lua"),
                 encoding="utf-8") as handle:
        faction_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + faction_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "activity_art_patch.lua"),
                 encoding="utf-8") as handle:
        activity_art_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + activity_art_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "skin_sale_patch.lua"),
                 encoding="utf-8") as handle:
        skin_sale_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + skin_sale_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "hero_boost_books_patch.lua"),
                 encoding="utf-8") as handle:
        boost_books_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + boost_books_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "guild_quest_ui_patch.lua"),
                 encoding="utf-8") as handle:
        guild_quest_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + guild_quest_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "account_settings_local_patch.lua"),
                 encoding="utf-8") as handle:
        account_settings_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + account_settings_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "token_shop_local_patch.lua"),
                 encoding="utf-8") as handle:
        token_shop_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + token_shop_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "battle_pass_purchase_patch.lua"),
                 encoding="utf-8") as handle:
        pass_purchase_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + pass_purchase_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "camp_shortcut_shelf_patch.lua"),
                 encoding="utf-8") as handle:
        camp_shortcut_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + camp_shortcut_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "expedition_training_gate_patch.lua"),
                 encoding="utf-8") as handle:
        expedition_training_gate_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + expedition_training_gate_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "arena_calendar_patch.lua"),
                 encoding="utf-8") as handle:
        arena_calendar_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + arena_calendar_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "faction_trial_calendar_patch.lua"),
                 encoding="utf-8") as handle:
        faction_trial_calendar_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + faction_trial_calendar_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "squads_refresh_patch.lua"),
                 encoding="utf-8") as handle:
        squads_refresh_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + squads_refresh_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "arena_result_patch.lua"),
                 encoding="utf-8") as handle:
        arena_result_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + arena_result_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "migration_visual_patch.lua"),
                 encoding="utf-8") as handle:
        migration_visual_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + migration_visual_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "skin_resource_catalog.lua"),
                 encoding="utf-8") as handle:
        skin_resource_catalog = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + skin_resource_catalog + "\n" + final_return
    with io.open(os.path.join(TOOLS, "migration_content_catalog.lua"),
                 encoding="utf-8") as handle:
        migration_content_catalog = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + migration_content_catalog + "\n" + final_return
    with io.open(os.path.join(TOOLS, "skin_discount_resources_patch.lua"),
                 encoding="utf-8") as handle:
        skin_discount_resources = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + skin_discount_resources + "\n" + final_return
    with io.open(os.path.join(TOOLS, "shape_material_icons_patch.lua"),
                 encoding="utf-8") as handle:
        shape_material_icons_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + shape_material_icons_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "shape_catalog_patch.lua"),
                 encoding="utf-8") as handle:
        shape_catalog_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + shape_catalog_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "dwarf_shape_shop_patch.lua"),
                 encoding="utf-8") as handle:
        dwarf_shape_shop_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + dwarf_shape_shop_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "ysildra_display_patch.lua"),
                 encoding="utf-8") as handle:
        ysildra_display_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + ysildra_display_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "got_content_patch.lua"), encoding="utf-8") as handle:
        got_content_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + got_content_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "global54_content_patch.lua"), encoding="utf-8") as handle:
        global54_content_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + global54_content_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "hero_handbook_display_patch.lua"),
                 encoding="utf-8") as handle:
        handbook_display_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + handbook_display_patch + "\n" + final_return
    # [阶段509] 官方打码的 4 个英雄（2377/2380/2422/2439）：Unit/Skill/Awakening/Item
    #   的文案在 AllLanguageCN 池里**没有键引用**（键是 32 位哈希，值在池里但没有
    #   可枚举的 key），于是运行时只能拿到 '******'。这里把池里的官方原文按技能 id
    #   钉回去。来源见 _docs/gen_hero4.py。
    with io.open(os.path.join(TOOLS, "hero4_display_patch.lua"),
                 encoding="utf-8") as handle:
        hero4_display_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + hero4_display_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "camp_appearance_patch.lua"),
                 encoding="utf-8") as handle:
        camp_appearance_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + camp_appearance_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "camp_building_patch.lua"),
                 encoding="utf-8") as handle:
        camp_building_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + camp_building_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "guild_boss_catalog_patch.lua"),
                 encoding="utf-8") as handle:
        guild_boss_catalog_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + guild_boss_catalog_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "dragon_restart_recovery_patch.lua"),
                 encoding="utf-8") as handle:
        dragon_restart_recovery_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + dragon_restart_recovery_patch + "\n" + final_return
    patch = patch.rsplit(final_return, 1)[0] + gallery_rotation_patch() + "\n" + bossbook_rotation_patch() + "\n" + final_return
    with io.open(os.path.join(TOOLS, 'equip_dungeon_patch.lua'), encoding='utf-8') as handle:
        equip_dungeon_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + equip_dungeon_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, 'destiny_quest_selection_patch.lua'), encoding='utf-8') as handle:
        destiny_quest_selection_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + destiny_quest_selection_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, 'quick_star_batch_patch.lua'), encoding='utf-8') as handle:
        quick_star_batch_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + quick_star_batch_patch + "\n" + final_return
    patch = (patch.rsplit(final_return, 1)[0] + mall_repair_patch() + "\n"
             + mall_native_offer_patch() + "\n" + final_return)
    with io.open(os.path.join(TOOLS, 'first_charge_panel_patch.lua'), encoding='utf-8') as handle:
        first_charge_panel_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + first_charge_panel_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, 'artifact_refine_result_patch.lua'), encoding='utf-8') as handle:
        artifact_refine_result_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + artifact_refine_result_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "equipment_pending_result_patch.lua"), encoding="utf-8") as handle:
        equipment_pending_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + equipment_pending_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, 'soldier_repair_patch.lua'), encoding='utf-8') as handle:
        soldier_repair_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + soldier_repair_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "dungeon_shop_reward_patch.lua"),
                 encoding="utf-8") as handle:
        dungeon_shop_reward_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + dungeon_shop_reward_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "pantheon_soldier_patch.lua"),
                 encoding="utf-8") as handle:
        pantheon_soldier_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + pantheon_soldier_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "lottery_metadata_patch.lua"),
                 encoding="utf-8") as handle:
        lottery_metadata_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + lottery_metadata_patch + "\n" + final_return
    with io.open(os.path.join(TOOLS, "guide_empty_srpg_patch.lua"),
                 encoding="utf-8") as handle:
        guide_empty_srpg_patch = handle.read()
    patch = patch.rsplit(final_return, 1)[0] + guide_empty_srpg_patch + "\n" + final_return
    import gacha_preview
    preview_ids = gacha_preview.pool_ids()
    if preview_ids:
        with io.open(os.path.join(TOOLS, "gacha_preview_patch.lua"), encoding="utf-8") as handle:
            preview_patch = handle.read().replace("__POOL_IDS__", ",".join(map(str, preview_ids)))
        patch = patch.rsplit(final_return, 1)[0] + preview_patch + "\n" + final_return
    return ("_G.__WOR_DIAMOND_SKU_BUY_BOOTSTRAP={%s}\n"
            "_G.__WOR_MONTHLY_CARD_BOOTSTRAP={%s}\n%s\n%s"
            % (rows, monthly_rows, patch, ""))


def main():
    args = sys.argv[1:]
    dur = 100
    for a in args:
        if a.isdigit():
            dur = int(a)
            break
    tag = "s366"

    ps(KILL_GAME)
    ps(KILL_GS)
    time.sleep(1.0)

    go = os.path.join(DOCS, "gsdk%s.out" % tag)
    if os.path.exists(go):
        try:
            os.remove(go)
        except Exception:
            pass
    e0 = dict(os.environ)
    e0["PYTHONUNBUFFERED"] = "1"
    gs = subprocess.Popen([sys.executable, "-u", "gsdk_srv.py", "443"], cwd=TOOLS, env=e0,
                          stdout=open(go, "w", encoding="utf-8", errors="replace"),
                          stderr=subprocess.STDOUT)
    time.sleep(2.0)

    log = os.path.join(DOCS, "%s.log" % tag)
    if os.path.exists(log):
        try:
            os.remove(log)
        except Exception:
            pass
    env = dict(os.environ)
    legacy_probes = "1" if legacy_network_probes_enabled() else "0"
    env.update({
        "WOR_MINIMAL": "1", "WOR_BULLETIN": "one",
        "WOR_PROBE86": legacy_probes, "WOR_PROBE86_FIX": legacy_probes,
        "WOR_PROBE168": legacy_probes,
        "WOR_BULLETIN_DELAY": "1.2", "WOR_CU_SEXT": "1",
        "WOR_RL102_MODE": "V2", "WOR_PUSH_SERVERTIME": "1",
        "WOR_ACCINFO_MODE": "empty", "PYTHONUNBUFFERED": "1",
    })
    p = subprocess.Popen([sys.executable, "-u", "dualsrv_spawn.py"], cwd=TOOLS, env=env,
                         stdout=open(log, "w", encoding="utf-8", errors="replace"),
                         stderr=subprocess.STDOUT)

    t0 = time.time()
    ready = False
    while time.time() - t0 < dur:
        time.sleep(0.4)
        try:
            txt = io.open(log, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        if "op=10101" in txt:
            ready = True
            break
        if "目标进程已退出" in txt:
            break
    print("10101 已收到:", ready)

    if ready:
        try:
            import frida
            dev = frida.get_local_device()
            target = None
            for proc in dev.enumerate_processes():
                if "watcher" in proc.name.lower():
                    target = proc
                    break
            if target:
                print("附着 pid=%d" % target.pid)
                session = dev.attach(target.pid)
                src = io.open(os.path.join(TOOLS, "probe_patch366.js"),
                              encoding="utf-8").read()
                script = session.create_script(src)
                script.load()
                print("arm366:", script.exports_sync.arm366(patch_with_shop_state()))
                # 等补丁装上 + 业务链跑完
                for _ in range(60):
                    time.sleep(0.5)
                    st = json.loads(script.exports_sync.get366())
                    if st.get("installed"):
                        print("补丁已安装 @n=%s out=%s"
                              % (st.get("n"), (st.get("out") or "")[:40]))
                        break
                print("waiting business chain ...")
                time.sleep(22.0)
                st = json.loads(script.exports_sync.get366())
                print("final state:", json.dumps(st, ensure_ascii=False)[:300])
                try:
                    session.detach()
                except Exception:
                    pass
        except Exception as e:
            print("frida 失败:", repr(e))

    # 统计
    print()
    print("=== 请求链 ===")
    try:
        txt = io.open(log, encoding="utf-8", errors="replace").read()
        ops = [int(m.group(1)) for m in re.finditer(r"\[4106\] <= op=(\d+)", txt)]
        print("  请求数 %d，去重 %d" % (len(ops), len(set(ops))))
        print("  ", " ".join(str(x) for x in ops))
        g = len(re.findall(r"generic_SC", txt))
        print("  generic_SC:", g)
    except Exception as e:
        print("  统计失败:", e)

    ps(KILL_GAME)
    for x in (p, gs):
        try:
            x.terminate()
        except Exception:
            pass
    for x in (p, gs):
        try:
            x.wait(timeout=4)
        except Exception:
            try:
                x.kill()
            except Exception:
                pass


if __name__ == "__main__":
    main()
