do
  if not rawget(_G, '__WOR_EXPEDITION_TRAINING_GATE') then
    local state = {version = 2, chapterTypeId = 120, unlockStageId = 1007009,
      challengeNpcId = 3100007, patchedChallengeNpc = false}
    _G.__WOR_EXPEDITION_TRAINING_GATE = state
    local ok, why = pcall(function()
      local tableClass = CData_ChapterType
      local get = assert(tableClass.GetValue_ByChapterTypeId)
      tableClass.GetValue_ByChapterTypeId = function(self, chapterTypeId, ...)
        local row = get(self, chapterTypeId, ...)
        if tonumber(chapterTypeId) == state.chapterTypeId and
           row and not row:GetError() then
          row.m_OpenPara = state.unlockStageId
          state.applied = true
        end
        return row
      end
      state.installed = true

      -- The expedition is a Challenge Fortress entry.  In this client build
      -- the fortress scene already contains hidden slot 3100007, while the
      -- camp-only 20254 row belongs to Marlik's ultimate trial.  Reuse the
      -- native fortress slot and point it at the official expedition form.
      local npcClass = rawget(_G, 'CData_CampNpc')
      local function patchRow(row)
        if not row then return end
        row.m_Attribution = 3
        row.m_NPCType = 1
        row.m_IfShowTop = 1
        row.m_NPCTopIconBg = 'Atlas_MainCity/magic_bubble_bg'
        row.m_NPCTopIcon = 'Atlas_CampsiteChallenge/challenge_icon_small_moontower'
        row.m_NPCTopEffect = 'fx_ui_npcicon_red'
        row.m_NPCTopIconAudio = 'play_ui_tower_click'
        row.m_NPCAssociatedinterface = 'ID_FORM_EXPEDITIONMAIN'
        -- Build a real managed Int32[][]; FunctionData reads .Length while
        -- evaluating the stage gate and rejects plain Lua tables.
        local intType = typeof(CS.System.Int32)
        local pair = CS.System.Array.CreateInstance(intType, 2)
        pair[0] = 0
        pair[1] = state.unlockStageId
        local pairs = CS.System.Array.CreateInstance(intType:MakeArrayType(), 1)
        pairs[0] = pair
        row.m_NpcUnlock = pairs
        row.m_FuncUnlock = 0
        row.m_NPCRes = 'unit_20305_low_h'
        state.patchedChallengeNpc = true
        return row
      end
      if npcClass then
        for _, getter in ipairs({'GetAll', 'GetAllData'}) do
          local original = npcClass[getter]
          if type(original) == 'function' and npcClass['__WOR_' .. getter] == nil then
            npcClass['__WOR_' .. getter] = original
            npcClass[getter] = function(self, ...)
              local rows = original(self, ...)
              local row = rows and rows[state.challengeNpcId]
              if row then patchRow(row) end
              return rows
            end
          end
        end
        for _, getter in ipairs({'GetValue_ById', 'GetValue_ByNpcId', 'GetValue_Bym_Id'}) do
          local original = npcClass[getter]
          if type(original) == 'function' and npcClass['__WOR_' .. getter] == nil then
            npcClass['__WOR_' .. getter] = original
            npcClass[getter] = function(self, id, ...)
              local row = original(self, id, ...)
              if tonumber(id) == state.challengeNpcId then patchRow(row) end
              return row
            end
          end
        end
      end

      -- Keep the native Campsite lifecycle untouched.  These methods are
      -- coroutine-backed; wrapping them changes their yield/return contract.
      state.campsiteHookInstalled = false
    end)
    if not ok then state.error = tostring(why) end
  end
end
