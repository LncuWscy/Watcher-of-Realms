-- Keep the faction-only seven-day cycle and daily counters on Shanghai midnight.
do
  local raid = mtRaidData()
  local cls = getmetatable(raid).__index
  if not cls.__offlineFactionMidnightV1 then
    local original = cls._GetFactionLoopConfig
    cls._GetFactionLoopConfig = function(self)
      local anchor, days = original(self)
      if type(anchor) == 'number' and anchor > 0 then
        anchor = math.floor((anchor + 28800) / 86400) * 86400 - 28800
      end
      return anchor, days
    end
    local stages = mtStageData()
    local stageClass = getmetatable(stages).__index
    local lastDay = math.floor((mtTimeData():GetServerTimeS() + 28800) / 86400)
    local function refreshDay(self)
      local today = math.floor((mtTimeData():GetServerTimeS() + 28800) / 86400)
      if today <= lastDay then return end
      lastDay = today
      local used = self.m_ChapterTodayChallengedTimes or {}
      used[9001] = 0
      for cid = 9101, 9109 do used[cid] = 0 end
      self.m_ChapterTodayChallengedTimes = used
      EventCenter:Broadcast(EventDefine.Chapter_TodayChallengeTimes_Clear)
      EventCenter:Broadcast(EventDefine.Chapter_ChallengeTime_Update)
      EventCenter:Broadcast(EventDefine.Refresh_Raid_RedPoint)
      EventCenter:Broadcast(EventDefine.Raid_Update)
    end
    local getCount = stageClass.GetChapterTodayChallengedTimes
    stageClass.GetChapterTodayChallengedTimes = function(self, ...)
      refreshDay(self)
      return getCount(self, ...)
    end
    local receiveCount = stageClass.HandlerMessage_Push_SetChapterChallengeTimes
    stageClass.HandlerMessage_Push_SetChapterChallengeTimes = function(self, ...)
      -- Clear yesterday before merging a packet containing today's first clear.
      refreshDay(self)
      return receiveCount(self, ...)
    end
    local getPeriod = cls.GetFactionTrailPeriod
    cls.GetFactionTrailPeriod = function(self, ...)
      refreshDay(mtStageData())
      return getPeriod(self, ...)
    end
    local main = require('UI/Form_FactionTrailMain')
    local updateMain = main.OnUpdateBySecond
    main.OnUpdateBySecond = function(self, ...)
      refreshDay(mtStageData())
      return updateMain(self, ...)
    end
    local dungeon = require('UI/Form_FactionTrailDungeon')
    local updateDungeon = dungeon.OnUpdate
    dungeon.OnUpdate = function(self, ...)
      refreshDay(mtStageData())
      return updateDungeon(self, ...)
    end
    cls.__offlineFactionMidnightV1 = true
  end
end
