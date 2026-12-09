do
  if not rawget(_G, '__WOR_GUILD_QUEST_UI') then
    local state = {}
    local ok, err = pcall(function()
      local cls = getmetatable(mtQuestData()).__index
      local remove = assert(cls.RemoveQuestDataById)
      cls.RemoveQuestDataById = function(self, questId, ...)
        local removed = remove(self, questId, ...)
        local config = CData_Quest:GetValue_ByID(questId)
        if config and not config:GetError()
            and config.m_QuestType == QuestTyupe.UnionDaily then
          -- Native removal leaves the cached sorted list pointing at old rows.
          self.m_QuestListDirtyMap = self.m_QuestListDirtyMap or {}
          self.m_QuestListDirtyMap[QuestTyupe.UnionDaily] = true
        end
        return removed
      end
      state.installed = true
    end)
    if not ok then state.error = tostring(err) end
    _G.__WOR_GUILD_QUEST_UI = state
  end
end
