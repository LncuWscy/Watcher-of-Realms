do
  if not rawget(_G, '__WOR_ARTIFACT_RESULT') then
    local state = {version = 1, failures = 0}
    local function hasResult(rows)
      return type(rows) == 'table' and type(rows[1]) == 'table'
        and tonumber(rows[1].uiAttrId) ~= nil and tonumber(rows[1].uiValue) ~= nil
    end
    for _, name in ipairs({'Form_ArtifactRefineSuccess', 'Form_ArtifactRefineSuccess2'}) do
      local form = require('UI/ArtifactPrefabs/' .. name)
      local active, close = assert(form.OnActive), assert(form.OnBtnCloseClicked)
      local function refresh(self, ...)
        if name == 'Form_ArtifactRefineSuccess' and self.m_Msg2 and not self.m_Msg1 then
          local data = self.m_CurrentArtifactData and self.m_CurrentArtifactData.data
          local row = data and mtArtifactData():GetAfDataById(data.iItemUid)
          -- Pushes update the cache before SC; do not reuse a stale first-roll flag.
          if row and hasResult(row.vDarkAttrs) then
            self.m_IsFirst = not hasResult(row.vTmpDarkAttrs)
          end
        end
        return active(self, ...)
      end
      form.OnActive = function(self, ...)
        self.__worResultError = nil
        local ok, result = pcall(refresh, self, ...)
        if ok then return result end
        self.__worResultError = tostring(result)
        self.m_PlayAnimation = nil
        self:KillTimer('Form_ArtifactRefineSuccess_OnActive')
        self:KillTimer('Form_ArtifactRefineSuccess2_OnSuccess2Select')
        if self.m_Click2Coroutine then self.m_Click2Coroutine:SetActive(true) end
        state.failures = state.failures + 1
        print('ARTIFACT_RESULT_RENDER_FAILED: ' .. tostring(result))
      end
      form.OnBtnCloseClicked = function(self, ...)
        if self.__worResultError then
          -- Closing a broken view never chooses, discards or rerolls paid results.
          self:Hide()
          return
        end
        return close(self, ...)
      end
    end
    _G.__WOR_ARTIFACT_RESULT = state
  end
end
