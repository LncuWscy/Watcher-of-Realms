do
  if not rawget(_G, '__WOR_EQUIP_DUNGEON') then
    local form = require('UI/Form_EquipSercet')
    local state = {version = 3}
    local enoughColor = UIUtil.Color(174, 159, 141)
    local missingColor = UIUtil.Color(224, 66, 66)
    local function isDungeon(chapter)
      return chapter == 3011 or chapter == 3012 or chapter == 3013
    end
    local stages, equipment = mtStageData(), mtEquipSecretData()
    local function currentPeriod()
      if not equipment.m_EquipSecretConfs then return nil end
      local chapters, index = equipment:GetCurrentEquipSecretRealmChapterIds()
      return equipment.m_EquipSecretConfs and equipment.m_EquipSecretConfs[index], chapters
    end
    local function captureCounts(counts, clear)
      local period, chapters = currentPeriod()
      if clear then state.period, state.used = nil, 0 end
      if not period then return end
      if state.period ~= period.m_ID then state.period, state.used = period.m_ID, 0 end
      local used
      for _, chapter in ipairs(chapters or {}) do
        local value = counts and counts[chapter]
        if value ~= nil then used = math.max(used or 0, tonumber(value) or 0) end
      end
      if used ~= nil then state.used = math.max(0, used) end
    end
    function state.periodLeft(chapter)
      if not isDungeon(chapter) then return nil end
      local period, chapters = currentPeriod()
      if not period then return 0 end
      if state.period ~= period.m_ID then state.period, state.used = period.m_ID, 0 end
      for _, id in ipairs(chapters or {}) do
        if id == chapter then return math.max(0, period.m_ChallengeCount - (state.used or 0)) end
      end
      return 0
    end
    local setCounts = assert(stages.HandlerMessage_Push_SetChapterChallengeTimes)
    stages.HandlerMessage_Push_SetChapterChallengeTimes = function(self, counts, clear)
      captureCounts(counts, clear)
      return setCounts(self, counts, clear)
    end
    -- A daily chapter reset must not reset this monthly/shared counter.
    captureCounts(stages.m_ChapterTodayChallengedTimes, true)
    local ticketCount = assert(equipment.GetCurrentEquipSecretRealmChallengeTimes)
    equipment.GetCurrentEquipSecretRealmChallengeTimes = function(self, chapter, ...)
      local tickets = ticketCount(self, chapter, ...)
      local left = state.periodLeft(chapter)
      return left and math.min(tickets, left) or tickets
    end
    local function limitTip()
      CS.LuaCallCS.ShowCommonTips('\u{672c}\u{671f}\u{6311}\u{6218}\u{6b21}\u{6570}\u{5df2}\u{7528}\u{5b8c}\u{ff0c}\u{8bf7}\u{7b49}\u{5f85}\u{4e0b}\u{671f}\u{5f00}\u{653e}')
    end
    local back = mtBackBattleData()
    local start = assert(back.StartBackBattle)
    back.StartBackBattle = function(self, stageId, maxTimes, multiCost, kind, grid)
      local cfg = stages:GetStageCfg(stageId)
      local left = cfg and state.periodLeft(cfg.m_ChapterId)
      if left then
        if left <= 0 then limitTip(); return false end
        maxTimes = maxTimes and math.min(maxTimes, left)
      end
      return start(self, stageId, maxTimes, multiCost, kind, grid)
    end
    local sort = assert(form._SortStageList)
    form._SortStageList = function(self, list)
      local selected = list and list[self.m_CurrentStageIndex]
      local results = table.pack(sort(self, list))
      if selected then
        for index, id in ipairs(list) do
          if id == selected then self.m_CurrentStageIndex = index; break end
        end
      end
      return table.unpack(results, 1, results.n)
    end
    local function refreshCost(self)
      if not isDungeon(self.m_ChapterId) then return end
      local data = mtEquipSecretData()
      local basic, permanent = data:GetEquipSecretRealmTicket(self.m_ChapterId)
      local items = mtItemData()
      local basicCount = basic and items:GetItemNumById(basic) or 0
      local permanentCount = permanent and items:GetItemNumById(permanent) or 0
      local useId = basic
      if basicCount <= 0 and permanentCount > 0 then
        useId = permanent
      end
      if useId and self.m_TicketIcon_Image then
        local cfg = CData_Item:GetValue_ByItemId(useId)
        if cfg and not cfg:GetError() then
          self.m_TicketIcon_Image:SetAtlasSprite('Atlas_Item', cfg.m_ItemRes)
        end
      end
      -- The resource bar owns inventory counts; this label is the per-fight cost.
      if self.m_TicketNum_Text then
        self.m_TicketNum_Text.text = '1'
        self.m_TicketNum_Text.color = (basicCount > 0 or permanentCount > 0) and enoughColor or missingColor
      end
    end
    for _, name in ipairs({'RefreshUI', 'OnUpdateBySecond'}) do
      local original = assert(form[name])
      form[name] = function(self, ...)
        local results = table.pack(original(self, ...))
        refreshCost(self)
        return table.unpack(results, 1, results.n)
      end
    end
    local checkLock = assert(form._CheckStageLock)
    form._CheckStageLock = function(self, stageId)
      if not isDungeon(self.m_ChapterId) then return checkLock(self, stageId) end
      if state.periodLeft(self.m_ChapterId) <= 0 then limitTip(); return false end
      local stages = mtStageData()
      if not stages:IsStageLocked(stageId) then return checkLock(self, stageId) end
      local cfg = stages:GetStageCfg(stageId)
      if not cfg or not isDungeon(cfg.m_ChapterId) then return checkLock(self, stageId) end
      local previous = cfg.m_PreStageId
      local missing = {}
      for index = 0, previous.Length - 1 do
        local id = previous[index]
        if id and id ~= 0 and not stages:IsStagePass(id) then
          local stage = stages:GetStageCfg(id)
          if not stage then return checkLock(self, stageId) end
          local chapter = stages:GetChapterCfg(stage.m_ChapterId)
          local name = chapter and chapter.m_mChapterName
          missing[#missing + 1] = (name and name ~= '' and (name .. ' - ') or '') .. stage.m_mStageIdDesc
        end
      end
      if #missing == 0 then return checkLock(self, stageId) end
      -- Native tips omit chapter names and have no branch for three prerequisites.
      CS.LuaCallCS.ShowCommonTips(CustomizeReplace(
        GetCommonText(DocDefines.STR_ChapterType_lock_2), '{0}', table.concat(missing, ' / ')))
      return false
    end
    state.refreshCost = refreshCost
    -- A rejected C# restart can leave the sweep waiting for a response forever.
    -- Quit only the matching native sweep; its normal finish event owns the UI.
    local function nativeSweep(stage)
      local slot = mtBackBattleData().m_SweepSlot
      if not slot or not slot:IsRuning() then return nil end
      stage = stage or slot:GetCurFightStageID()
      if slot:GetCurFightStageID() ~= stage then return nil end
      local cfg = stages:GetStageCfg(stage)
      if not cfg or not isDungeon(cfg.m_ChapterId) then return nil end
      local manager = CS.MultithreadingBattle.BackBattleManager.Instance
      local flags = CS.System.Reflection.BindingFlags.Instance | CS.System.Reflection.BindingFlags.NonPublic
      local field = manager:GetType():GetField('m_SweepSlot', flags)
      assert(field, 'native sweep slot field is unavailable')
      local native = field:GetValue(manager)
      if not native or tonumber(native.StageID) ~= stage
        or tonumber(native.iBattleId) ~= tonumber(slot.m_Uid) then return nil end
      return native, flags
    end
    function state.finishRejectedSweep(op, code, request)
      op = tonumber(op)
      if (op ~= 10604 and op ~= 10618) or not tonumber(code) or tonumber(code) == 0 then return false end
      if not request then return false end
      if type(request) == 'string' then
        request = sdp.unpack(request, op == 10604 and MTTDProto.Cmd_Stage_StartChallenge_CS
          or MTTDProto.Cmd_Stage_ReStartChallenge_CS)
      end
      if tonumber(request.iFightSceneType) ~= 2 then return false end
      local stage = tonumber(request.iStageId)
      local native = stage and nativeSweep(stage)
      if not native then return false end
      native:Quit()
      return true
    end
    -- C# stage handlers bypass Lua network callbacks. Their error handlers set
    -- Finish/Normal, but a sweep can remain in WaitInfo. Do not use a timeout:
    -- stop only this verified failed native slot, never a pending settlement.
    function state.recoverNativeRejection()
      local native, flags = nativeSweep()
      if not native then return false end
      local function value(name)
        local class = native:GetType()
        while class do
          local field = class:GetField(name, flags)
          if field then return CS.System.Convert.ToInt32(field:GetValue(native)) end
          class = class.BaseType
        end
        error('native sweep field is unavailable: ' .. name)
      end
      if value('m_state') ~= 1 or value('m_failCondition') ~= 1
        or value('m_runingState') ~= 1 then return false end
      native:Quit()
      return true
    end
    local reward = require('UI/Form_SweepReward')
    local update = assert(reward.OnUpdateBySecond)
    reward.OnUpdateBySecond = function(self, ...)
      local ok, why = pcall(state.recoverNativeRejection)
      if not ok and log and log.warn then log.warn('[equip sweep recovery] ' .. tostring(why)) end
      return update(self, ...)
    end
    local network = mtNetworkManager and mtNetworkManager()
    if network and network._NetworkEventCallback then
      local callback = network._NetworkEventCallback
      network._NetworkEventCallback = function(self, op, data, code, request)
        local ok, why = pcall(state.finishRejectedSweep, op, code, request)
        if not ok and log and log.warn then log.warn('[equip sweep stop] ' .. tostring(why)) end
        return callback(self, op, data, code, request)
      end
    end
    _G.__WOR_EQUIP_DUNGEON = state
  end
end
