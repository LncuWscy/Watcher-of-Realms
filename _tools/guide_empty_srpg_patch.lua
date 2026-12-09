do
  if not rawget(_G, '__WOR_EMPTY_SRPG_GUIDE') then
    local state = {version=1, completed=0}
    local guide = mtGameGuide()
    local class = guide.class or getmetatable(guide).__index
    local original = assert(class.OnSingleton)
    local function finishEmpty(self)
      local script = self.m_curScript
      if not script or script.m_ScriptName ~= 'Singleton_GuideToSRPG_20'
        or script.ScriptId ~= 20 then return false end
      if type(script.m_NodeSaves) ~= 'table' or next(script.m_NodeSaves) ~= nil
        or type(script.m_nodes) ~= 'table' then return false end
      local count, entry = 0, nil
      for _,node in pairs(script.m_nodes) do count=count+1; entry=node end
      if count ~= 1 or type(entry) ~= 'table' then return false end
      local data = entry.m_sd
      if type(data) ~= 'table' or data.nodeTypeId ~= 103 or data.m_ver ~= 0
        or type(data.triggerOuts) ~= 'table' or next(data.triggerOuts) ~= nil
        or type(data.triggerIns) ~= 'table' or next(data.triggerIns) ~= nil
        or self.m_forSave_MissionOrLevel ~= 20 or self.m_forSave_Version ~= 0
        or not self.m_forSave_SaveToInfo then return false end
      -- This generated version has no actions or save node. Use native Save so
      -- its zero-version completion is reported through the normal protocol.
      self:Save(0, false)
      self:CloseCurGuide()
      state.completed=state.completed+1
      return true
    end
    state.finishEmpty=finishEmpty
    state.original=original
    class.OnSingleton=function(self, name, ...)
      local result=original(self, name, ...)
      if name == 'Singleton_GuideToSRPG_20' then finishEmpty(self) end
      return result
    end
    _G.__WOR_EMPTY_SRPG_GUIDE=state
    finishEmpty(guide)
  end
end
