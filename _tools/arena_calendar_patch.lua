-- The stock client calculates weekly seasons and multi-day rules locally.
-- Keep those arena-only clocks consistent with the offline server calendar.
do
  local pvp = mtPVPData()
  local class = getmetatable(pvp).__index
  if not class.__offlineCalendarV1 then
    local function bounds()
      local now = mtTimeData():GetServerTimeS()
      local d = os.date('!*t', now + 28800)
      local nextMonth, nextYear = d.month + 1, d.year
      if nextMonth == 13 then nextMonth, nextYear = 1, nextYear + 1 end
      local finish = mtTimeData():GetServerTimesByStrYMDHMS(
        string.format('%04d-%02d-01 00:00:00', nextYear, nextMonth))
      return now, d, finish
    end
    class.GetSeasonRemainTimeS = function(self)
      local now, _, finish = bounds()
      return math.max(0, finish - now)
    end
    class.GetSeasonEndTime = function(self)
      local _, _, finish = bounds()
      return finish
    end
    class.GetSeasonWeekName = function(self)
      local _, d = bounds()
      return string.format('%04d年%02d月赛季', d.year, d.month), ''
    end
    class.IsLastSeasonResetTimeInCurrentWeek = function(self)
      local _, d = bounds()
      local old = os.date('!*t', (tonumber(self.m_iLastSeasonResetTime) or 0) + 28800)
      return old.year == d.year and old.month == d.month
    end
    local original = class._UpdateLastRefreshStageTime
    class._UpdateLastRefreshStageTime = function(self, ...)
      original(self, ...)
      local rule = self:GetSquadsRule(self.m_iPVPLastStageID)
      if rule and rule.m_RuleId then
        self.m_PvpRuleId = rule.m_RuleId
        self.m_iLastRefreshStageTime = mtTimeData():GetServerTimeNextDay0Clock()
      end
    end
    local form = package.loaded['UI/Form_PVPMain']
    if form then
      local old = form.OnUpdateBySecond
      form.OnUpdateBySecond = function(self, ...)
        local result = table.pack(old(self, ...))
        if self.m_SeasonCountdown_Text then
          self.m_SeasonCountdown_Text.text = '每月结算：' ..
            mtTimeData():FormatTimeDHMS(mtPVPData():GetSeasonRemainTimeS())
        end
        return table.unpack(result, 1, result.n)
      end
    end
    class.__offlineCalendarV1 = true
  end
end

-- The server chooses one stage family for its monthly arena. The stock
-- seasonal period must not hide that family's real best-record lineups.
do
  local pvp = mtPVPData()
  local class = getmetatable(pvp).__index
  if not class.__offlineRecordRulesV1 then
    local original = class.GetPVPPeriodRuleIds
    class.GetPVPPeriodRuleIds = function(self)
      local stage = tonumber(self.m_iPVPLastStageID) or 0
      local rule = stage > 0 and self:GetSquadsRule(stage) or nil
      local id = rule and tonumber(rule.m_RuleId)
      if id and id > 0 then
        local first = math.floor((id - 1) / 3) * 3 + 1
        return {first, first + 1, first + 2}
      end
      return original(self)
    end
    class.__offlineRecordRulesV1 = true
  end
end
