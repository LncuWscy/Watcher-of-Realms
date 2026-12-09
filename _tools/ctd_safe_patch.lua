------------------------------------------------------------------------------
-- CTD / 协作房间（Cooperate）安全桩 —— 2026-12-07 客户「卡 64%」的真正原因
--
-- 【证据】客户 dump（Watcher of Realms.exe.14384.dmp）里挖出来的 Lua traceback：
--     UI/Common/UIStatic.lua:380      in function 'ShowUI'
--     common/Managers.lua:779         in function 'mtCTDData'
--     common/RequireEx.lua:44         in function 'require'
--     [C]                             in upvalue 'oldRequire'
--     GameData/CTDData.lua:38         in method 'ctor'
--     GameData/CTDData.lua:331        in method 'SetMatchState'   <-- 崩在这里
--   紧接着是 0xC0000005（读 0x7ff86d2eba10）@ 0x7ff81f7d5afe，进程直接死。
--
-- 【机制】UIStatic.ShowUI 每次开界面都会执行
--     if mtCTDData():TryToBlockFormSquads() then ... end
--   于是第一次 ShowUI 就把 CTDData 懒加载起来；ctor 里 SetMatchState 打到 nil，
--   客户端在「正在为您构建泰亚魔幻大陆」那一步（加载条 64%）直接崩 ——
--   玩家看到的不是「报错」，而是画面永远停住。
--
-- 【为什么可以直接空实现】离线私服一条 CTD 协议都没实现（服务端全库没有 CTD /
--   Cooperate 的任何 op），这个模块本来就没有任何可用数据。与其让它半死不活地
--   构造然后崩进程，不如让它「功能关闭 + 方法齐全、全部返回 nil」：
--     · TryToBlockFormSquads 返回 false ⇒ 不拦编队（ShowUI 里那句条件直接跳过）
--     · IsCTDFuncOpen / IsCTDCalendarOpen / … 全 false ⇒ 入口不显示、不拉起协作战
--   注意 __index 故意返回「一个返回 nil 的函数」而不是 nil：这样任何漏写的方法
--   被 :调用() 也只是拿到 nil，不会抛 "attempt to call a nil value"（那就是这次崩溃的形态）。
------------------------------------------------------------------------------
do
  if not rawget(_G, '__WOR_CTD_SAFE') then
    local stub = {}

    -- 入口 / 状态判定：一律关闭
    stub.IsCTDFuncOpen           = function() return false end
    stub.IsCTDCalendarOpen       = function() return false end
    stub.IsCTDShopOpen           = function() return false end
    stub.IsCTDActivityHallOpen   = function() return false end
    stub.IsCTDStage              = function() return false end
    stub.IsNeedShowMatchDetail   = function() return false end
    stub.TryToBlockFormSquads    = function() return false end

    -- 行为入口：全部空转
    stub.TryToOpenCTD            = function() return end
    stub.TryToStartBattle        = function() return end
    stub.SetMatchState           = function() return end
    stub.SetBeginType            = function() return end
    stub.CheckMatchState         = function() return end
    stub.CheckStageEndlessMode   = function() return end
    stub.Reset                   = function() return end
    stub.RefreshCurrentRoomIndexAndData = function() return end
    stub.RefreshCurrentRoomDamage = function() return end
    stub.RefreshPassStages       = function() return end
    stub.SetCurrentSelectedIndex = function() return end
    stub.SetInviteLoc            = function() return end
    stub.InitData                = function() return end

    -- 查询类：返回无害的空值
    stub.GetCurrentCTDGroupExtensionId = function() return nil end
    stub.GetRewardTimesAvailable = function() return 0 end
    stub.GetCurrentRoomInfo      = function() return nil end
    stub.GetCurrentRoomIndex     = function() return 0 end
    stub.GetCurrentMaxIndex      = function() return 0 end
    stub.GetCurrentRoomId        = function() return 0 end
    stub.GetCurrentRoomDamage    = function() return 0 end
    stub.GetCurrentSelectedIndex = function() return 0 end
    stub.GetPassedIndex          = function() return 0 end
    stub.GetRoomIndexByRoomId    = function() return 0 end
    stub.GetCurrentRoomConfigs   = function() return nil end
    stub.GetCurrentScheduleData  = function() return nil end
    stub.GetCurrentSysInfo       = function() return nil end
    stub.GetShopData             = function() return nil, nil end
    stub.GetBattleSettlement     = function() return nil end
    stub.GetMessageCTDGetInit    = function() return nil end
    stub.GetRoleProfile          = function() return nil end
    stub.GetRecruitmentList      = function() return nil, nil end
    stub.GetInviteLockList       = function() return nil end

    -- 发协议：全部丢弃（服务端本来也没实现）
    stub.SendMessageCTDGetInit           = function() return end
    stub.SendMessage_CTD_TriggerSettlementAsync = function() return end
    stub.SendMessageCTDCreateRoom        = function() return end
    stub.SendMessageCTDLeaveRoom         = function() return end
    stub.SendMessageCTDPostRecruitment   = function() return end
    stub.SendMessageCTDGetInviteList     = function() return end
    stub.SendMessageCTDInviteToRoom      = function() return end
    stub.SendMessageCTDJoinRoom          = function() return end
    stub.SendMessageCTDStartMatch        = function() return end
    stub.SendMessageCTDStartBattle       = function() return end
    stub.SendMessageCTDKickPlayer        = function() return end
    stub.SendMessageCTDChangeStage       = function() return end
    stub.SendMessageCTDCancelMatch       = function() return end
    stub.SendMessageCTDGetRank           = function() return end
    stub.SendMessageCTDGetShop           = function() return end
    stub.SendMessageCTDGetRecruitmentList = function() return end
    stub.SendMessage_CTD_ShopBuyAsync    = function() return end
    stub.ClearCurrentRoomId              = function() return end
    stub.ClearCurrentRoomInfo            = function() return end

    setmetatable(stub, {__index = function() return function() return nil end end})

    local function getStub() return stub end
    -- Managers.lua 里 mtCTDData 是**全局函数**（同 mtStageData / mtPlayerData 一族），
    -- 覆盖全局即可让所有调用点（82 处）全部命中桩。
    _G.mtCTDData = getStub
    -- 兜底：万一某个模块把 Managers 表缓存下来了，也把它那份换掉。
    pcall(function()
      local mm = rawget(_G, 'Managers')
      if type(mm) == 'table' and rawget(mm, 'mtCTDData') ~= nil then
        mm.mtCTDData = getStub
      end
    end)

    -- ★2026-12-08 复发根因：崩溃链这次走 functions.lua:334 → require("GameData/CTDData")
    --   → ctor:38 → SetMatchState:331，绕过了 mtCTDData 全局桩。把 package.loaded
    --   里的 CTDData 类也换成安全类，任何 require 路径都拿不到真类。
    pcall(function()
      local function safeClass()
        local cls = {}
        cls.__index = cls
        -- 单例：new()/GetInstance() 都返回同一个安全实例
        local inst = setmetatable({}, {__index = function(_, k)
          if k == 'ctor' then return function() return end end
          return function() return nil end
        end})
        inst.ctor = function() return end
        inst.SetMatchState = function() return end
        inst.TryToBlockFormSquads = function() return false end
        function cls:new(...) return inst end
        function cls.ctor(self, ...) return end
        function cls.GetInstance() return inst end
        setmetatable(cls, {__index = function(_, k) return function() return nil end end})
        return cls
      end
      local SC = safeClass()
      local loaded = package and package.loaded
      if loaded then
        -- 覆盖所有可能的 require key（斜杠/点/短名）
        for _, key in ipairs({
          'GameData/CTDData', 'GameData.CTDData', 'CTDData',
          'GameData/CTDData.lua', 'Lua/GameData/CTDData'
        }) do
          loaded[key] = SC
        end
      end
      -- 有些 require 包装器缓存到全局，也一并换掉
      if rawget(_G, 'CTDData') ~= nil then _G.CTDData = SC end
    end)

    rawset(_G, '__WOR_CTD_SAFE', {version = 1})
  end
end
