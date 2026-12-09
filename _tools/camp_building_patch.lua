do
  if not rawget(_G, '__WOR_CAMP_BUILDING') or __WOR_CAMP_BUILDING.version < 2 then
    local state = {version = 2}
    _G.__WOR_CAMP_BUILDING = state
    local ok, why = pcall(function()
      local class = require('GameData/CampsiteData')
      local function triples(value)
        local result = {}
        for part in tostring(value or ''):gmatch('[^;]+') do
          local id, num, extra = part:match('^%s*(%d+)[,/]%s*(%d+)[,/]%s*(%d+)%s*$')
          if id then result[#result + 1] = {tonumber(id), tonumber(num), tonumber(extra)} end
        end
        return result
      end
      -- Migrated data uses commas; this old native method only parses slashes.
      class.GetGoldMineProductionConfig = function(self, requestedLevel)
        local level = requestedLevel or self:GetBuildLevel(CampsiteBuildType.GoldMine)
        if not level or level <= 0 then return end
        local cfg = CData_CampsiteGoldMine:GetValue_ByBuildingIDAndLevel(CampsiteBuildType.GoldMine, level)
        if not cfg or cfg:GetError() then return end
        local items = {}
        for _, row in ipairs(triples(cfg.m_BaseOutPut)) do
          items[#items + 1] = {iID = row[1], iNum = row[2], Time = row[3]}
        end
        local randomItem = {iID = CampsiteRandomItemId, iNum = 1,
          Time = cfg.m_RandomOutPut, RandomItemList = {}}
        for _, row in ipairs(triples(cfg.m_RandomPool)) do
          randomItem.RandomItemList[#randomItem.RandomItemList + 1] = {
            iID = row[1], iNum = row[2], Probability = row[3]}
        end
        items[#items + 1] = randomItem
        return items
      end
      local functions = require('GameData/FunctionData')
      local getAll = assert(functions._GetAllUnlock_Base)
      functions._GetAllUnlock_Base = function(self, ...)
        local unlocked, absent = getAll(self, ...)
        -- Native Function_UnlockMax excludes reserved ID 10005. Evaluate only
        -- this missing row using the normal server-provided conditions.
        local cfg = mtActivityData():GetFunctionData(10005)
        if cfg then unlocked[10005] = self:_CheckUnlock(cfg, self.FunctionType.Base) end
        return unlocked, absent
      end
      local function tick(form)
        if not g_DataReady or not form:IsActive() or CS.DataExchanger.Instance:IsInBattle() then return end
        local time = CS.UnityEngine.Time.realtimeSinceStartup
        if time - (state.lastCheck or -10) < 2 then return end
        state.lastCheck = time
        local f, data = mtFunctionData(), mtCampsiteData()
        if not f.m_Init or not mtActivityData():GetFunctionData(10005) then return end
        if not f:GetUnlocking(10005, f.FunctionType.Base) then
          f:RemoveUnlock(10005, f.FunctionType.Base)
          return
        end
        f:Unlock(10005, f.FunctionType.Base)
        if not data:IsInit() then
          if time - (state.lastRequest or -20) >= 10 then
            state.lastRequest = time
            data:SendMessage_CampBuilding_GetInit()
          end
          return
        end
        local camp = mtCampsiteManager():GetCurrentCampsite()
        if camp and camp ~= state.camp and not state.loading then
          state.loading = true
          start_LuaCoroutine(function()
            local worked, err = pcall(function() mtCampsiteWorld():AddAllBuildingNpc_LuaCoroutine() end)
            state.loading = false
            if worked then state.camp = camp else state.error = tostring(err) end
          end)
        end
      end
      state.tick = tick
      local main = require('UI/Form_MainCity')
      local update = assert(main.OnUpdate)
      main.OnUpdate = function(self, ...)
        local result = table.pack(update(self, ...))
        local worked, err = pcall(tick, self)
        if not worked then state.error = tostring(err) end
        return table.unpack(result, 1, result.n)
      end
      state.installed = true
    end)
    if not ok then state.error = tostring(why) end
  end
end
