do
  local config = assert(rawget(_G, '__WOR_BOSSBOOK_ROTATION_CONFIG'))
  if not rawget(_G, '__WOR_BOSSBOOK_ROTATION') then
    local normal = require('GameData/BossRushData')
    local hard = require('GameData/BossRushHardData')
    local schedules, times = CData_BossRushActivitySchedule, CData_BossRushActivityBossTime
    local nativeSchedule = schedules.GetValue_ByScheduleID
    local nativeTimes = times.GetValue_ByScheduleID
    local nativeBossTime = times.GetValue_ByScheduleIDAndBossID
    local nativeHasTime = times.HasData
    local nativeHasSchedule = schedules.HasData
    local sources = {}
    for _, list in ipairs({config.normalTemplates, config.hardTemplates}) do
      for _, id in ipairs(list) do
        local source = nativeSchedule(schedules, id)
        assert(source and not source:GetError(), 'Missing boss book template: ' .. id)
        local bosses = nativeTimes(times, id)
        local present = false
        if bosses then for _ in pairs(bosses) do present = true; break end end
        assert(present, 'Missing boss book boss times: ' .. id)
        sources[id] = {schedule = source, bosses = bosses}
      end
    end
    local state, journal = {version = 1, periodSeconds = config.periodSeconds}, {}
    local function date(timestamp)
      return os.date('!%Y-%m-%d %H:%M:%S', timestamp)
    end
    local function issueKind(issue)
      if type(issue) ~= 'number' then return nil end
      if issue >= config.hardBase and issue < config.hardBase + 100000 then return 3 end
      if issue >= config.normalBase and issue < config.normalBase + 100000 then return 1 end
    end
    state.row = function(kind, timestamp, issue)
      local now = tonumber(timestamp) or mtTimeData():GetServerTimeS()
      local base = kind == 3 and config.hardBase or config.normalBase
      local list = kind == 3 and config.hardTemplates or config.normalTemplates
      local cycle = issue and (issue - base) or math.floor((now - config.anchor) / config.periodSeconds)
      local sourceId = list[cycle % #list + 1]
      local startTime = config.anchor + cycle * config.periodSeconds
      local endTime = startTime + config.periodSeconds
      local id = base + cycle
      assert(id > 0 and id <= 2147483647, 'Boss book issue overflow')
      local row = setmetatable({m_ScheduleID = id, m_StartTime = date(startTime),
        m_EndTime = date(endTime), GetError = function() return false end},
        {__index = function(_, key) return sources[sourceId].schedule[key] end})
      return row, startTime, endTime, sourceId
    end
    local function bossRows(issue)
      local kind = issueKind(issue)
      if not kind then return nil end
      local _, first, last, source = state.row(kind, nil, issue)
      local rows = {}
      for key, value in pairs(sources[source].bosses) do
        rows[key] = setmetatable({m_ScheduleID = issue, m_StartTime = date(first),
          m_EndTime = date(last), GetError = function() return false end},
          {__index = function(_, name) return value[name] end})
      end
      return rows
    end
    local function replace(target, key, value)
      assert(type(target[key]) == 'function', 'Missing boss book method: ' .. key)
      journal[#journal + 1] = {target = target, key = key, value = rawget(target, key)}
      rawset(target, key, value)
    end
    state.rollback = function()
      for i = #journal, 1, -1 do
        local change = journal[i]
        rawset(change.target, change.key, change.value)
      end
      _G.__WOR_BOSSBOOK_ROTATION = nil
    end
    local ok, err = pcall(function()
      local functionOpen = function(showTip)
        local functions = mtFunctionData()
        return functions:IsUnlock(MTTD.Function_BossRush, functions.FunctionType.Base, showTip)
      end
      state.isUnlocked = functionOpen
      state.openEntry = function()
        if not functionOpen(true) then return false end
        local data = mtBossRushData()
        data:_ReCalculateTime()
        if not data:IsBossRushFuncOpen() or not next(data:GetOpenBossIds() or {}) then
          return false
        end
        data:TryToOpenEntry()
        return true
      end
      -- The stock challenge card targets the timed Activity Hall tab.
      local challenge = require('UI/Form_SuperDungeonEntrance')
      replace(challenge, '_GotoBossRush', state.openEntry)

      replace(schedules, 'HasData', function(self, issue, ...)
        if issueKind(issue) then return true end
        return nativeHasSchedule(self, issue, ...)
      end)
      replace(times, 'HasData', function(self, issue, boss, ...)
        local rows = bossRows(issue)
        if rows then
          for _, row in pairs(rows) do
            if boss == nil or row.m_BossID == boss then return true end
          end
          return false
        end
        return nativeHasTime(self, issue, boss, ...)
      end)
      replace(schedules, 'GetValue_ByScheduleID', function(self, issue)
        local kind = issueKind(issue)
        if kind then return state.row(kind, nil, issue) end
        return nativeSchedule(self, issue)
      end)
      replace(times, 'GetValue_ByScheduleID', function(self, issue)
        return bossRows(issue) or nativeTimes(self, issue)
      end)
      replace(times, 'GetValue_ByScheduleIDAndBossID', function(self, issue, boss)
        local rows = bossRows(issue)
        if rows then
          for _, row in pairs(rows) do
            if row.m_BossID == boss then return row end
          end
        end
        return nativeBossTime(self, issue, boss)
      end)
      local function install(data, kind)
        replace(data, '_InitBossRushSchedule', function(self)
          local now = mtTimeData():GetServerTimeS()
          local row, _, last = state.row(kind, now)
          local following, first = state.row(kind, last)
          self.m_CurConfig, self.m_iCurEndTime, self.m_iIssueId = row, last, row.m_ScheduleID
          self.m_NextConfig, self.m_iNextIssueId, self.m_iNextStartTime = following, following.m_ScheduleID, first
        end)
        local init = data._HandlerMessage_BossRush_GetInit
        replace(data, '_HandlerMessage_BossRush_GetInit', function(self, msg)
          local row = state.row(kind)
          if self.m_iIssueId ~= row.m_ScheduleID then self:_Reset() end
          self.m_vBossRushUnit = nil
          return init(self, msg)
        end)
        replace(data, '_ReCalculateTime', function(self)
          local row = state.row(kind)
          if self.m_iIssueId ~= row.m_ScheduleID then
            self.m_vBossRushUnit = nil
            self:_Reset()
            local now = mtTimeData():GetServerTimeS()
            if not state.lastRequest or now - state.lastRequest >= 5 then
              state.lastRequest = now
              mtBossRushData():SendMessage_BossRush_GetInit()
            end
          end
        end)
      end
      install(normal, 1)
      install(hard, 3)
    end)
    if not ok then state.rollback(); error(err) end
    _G.__WOR_BOSSBOOK_ROTATION = state
  end
end
