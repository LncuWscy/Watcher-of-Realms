do
  if not rawget(_G, '__WOR_DESTINY_QUEST_SELECTION') then
    local state = {version = 1}
    local function locked(quest)
      local value = quest and tonumber(quest.m_State)
      return value ~= nil and value < RewardState.Not
    end
    function state.ordered(list)
      local rows, positions = {}, {}
      for index, quest in ipairs(list or {}) do
        rows[index], positions[quest] = quest, index
      end
      -- Native UI selects the first unclaimed row, including locked rows.
      -- Inserted prerequisites can have a later display order than dependents.
      table.sort(rows, function(a, b)
        local ga, gb = a.m_Config.m_QuestGroup, b.m_Config.m_QuestGroup
        if ga ~= gb then return ga < gb end
        local la, lb = locked(a), locked(b)
        if la ~= lb then return not la end
        return positions[a] < positions[b]
      end)
      return rows
    end
    local view = require('UI/View/Destiny/DestinyMainView')
    local refresh = assert(view._Refresh)
    view._Refresh = function(self, list, ...)
      return refresh(self, state.ordered(list), ...)
    end
    local data = mtQuestData()
    local current = assert(data.GetCurrentDestinyQuest)
    data.GetCurrentDestinyQuest = function(self, ...)
      local quest = current(self, ...)
      if not locked(quest) then return quest end
      local group = quest.m_Config.m_QuestGroup
      local best
      for _, candidate in ipairs(self:GetQuestListByType(QuestTyupe.DestinyRoad) or {}) do
        local cfg = candidate.m_Config
        local value = tonumber(candidate.m_State)
        if cfg.m_QuestGroup == group and value and value >= RewardState.Not
          and value < RewardState.Got then
          if not best or cfg.m_QuestOrder < best.m_Config.m_QuestOrder
            or (cfg.m_QuestOrder == best.m_Config.m_QuestOrder
              and cfg.m_ID < best.m_Config.m_ID) then best = candidate end
        end
      end
      return best or quest
    end
    _G.__WOR_DESTINY_QUEST_SELECTION = state
  end
end
