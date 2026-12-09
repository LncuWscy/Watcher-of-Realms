do
  if not rawget(_G, '__WOR_FIRST_EQUIPMENT_MUTATION') then
    local state = {version = 2}
    local form = require('UI/EquipGem/Form_EquipGemSuccess3')
    local active, inactive, close = assert(form.OnActive), assert(form.OnInactive), assert(form.OnBtnCloseClicked)
    local function reload(self, data, reason)
      print('EQUIPMENT_RESULT_RESYNC: ' .. tostring(reason))
      self:Hide()
      -- Only the native authoritative list handler may clear/rebuild pending state.
      local ok, why = pcall(function() data:SendMessage_Equip_GetList() end)
      if not ok then print('EQUIPMENT_RESULT_RESYNC_FAILED: ' .. tostring(why)) end
    end
    local function render(self, data, ...)
      local ok, why = pcall(active, self, ...)
      if not ok then reload(self, data, why) end
    end
    local function firstMutation(self, data)
      if data.m_EquipGemNewEquipResult then return nil end
      local pending = data:GetEquipGemNewEquip()
      if not pending then
        local container = self.m_DataContainer
        local message = container and container[MTTDProto.CmdId_Equip_BlessEffect_SC]
        local old = container and container.m_CurrentEquipSelected
        if not old or not message or not message.stTmpEquipData then return nil end
        if (tonumber(old.iVaryEffectId) or 0) > 0 then return nil end
        pending = {EquipGemType = EquipGemType.Mutation3,
          EquipData = data:CreateEquip(message.stTmpEquipData)}
      end
      if pending.EquipGemType ~= EquipGemType.Mutation3 or not pending.EquipData then return nil end
      local candidate = pending.EquipData
      local old = data:GetEquipByUid(candidate.iItemUid)
      if old and (tonumber(old.iVaryEffectId) or 0) > 0 and
         old.iVaryEffectId == candidate.iVaryEffectId then return nil, true end
      if not old or (tonumber(old.iVaryEffectId) or 0) > 0 or
         (tonumber(candidate.iVaryEffectId) or 0) <= 0 then return nil end
      -- The native sender needs the exact paid candidate to build its result cache.
      data.m_EquipGemNewEquip = pending
      return pending
    end
    form.OnActive = function(self, ...)
      if self.__worMutationConfirming then return end
      local data = mtEquipData()
      local pending, resync = firstMutation(self, data)
      if resync then return reload(self, data, 'matching result already in equipment cache') end
      if not pending then return render(self, data, ...) end
      self.__worMutationToken = (self.__worMutationToken or 0) + 1
      local token = self.__worMutationToken
      self.__worMutationConfirming = true
      -- Native first-roll UI has no old-result choice. Confirm through the normal
      -- server request before the success form consumes the confirmed result.
      data:SendMessage_Equip_BlessEffect_Choose(true, function(ok)
        if self.__worMutationToken ~= token then return end
        self.__worMutationConfirming = nil
        if not ok then
          print('EQUIPMENT_FIRST_MUTATION_CONFIRM_FAILED: paid candidate retained')
          return reload(self, data, 'confirmation failed; reload authoritative pending state')
        end
        return render(self, data)
      end)
    end
    form.OnInactive = function(self, ...)
      self.__worMutationToken = (self.__worMutationToken or 0) + 1
      self.__worMutationConfirming = nil
      return inactive(self, ...)
    end
    form.OnBtnCloseClicked = function(self, ...)
      if self.__worMutationConfirming then return self:Hide() end
      return close(self, ...)
    end
    _G.__WOR_FIRST_EQUIPMENT_MUTATION = state
  end
end

do
  if CData_GemBlessBase and CData_GemBlessMasterAttrGrow and
     not rawget(_G, '__WOR_EXCLUSIVE_EQUIPMENT_GEMS') then
    local supported = {[1]=true, [4]=true, [6]=true, [8]=true, [10]=true, [11]=true}
    local configs = CData_GemBlessBase:GetAll()
    for _, row in ipairs(configs) do
      if supported[row.m_FuncID] then
        local hasNine = false
        for value in string.gmatch(row.m_EquipQuality, '%d+') do
          if tonumber(value) == 9 then hasNine = true end
        end
        if not hasNine then
          local cost = string.match(row.m_Cost, '8,([^;]+)')
          assert(cost, 'exclusive equipment gem cost missing')
          row.m_EquipQuality = row.m_EquipQuality .. ',9'
          row.m_Cost = string.gsub(row.m_Cost, ';+$', '') .. ';9,' .. cost .. ';'
        end
      end
    end
    local grow = CData_GemBlessMasterAttrGrow.GetValue_ByQualityAndAdvanceID
    CData_GemBlessMasterAttrGrow.GetValue_ByQualityAndAdvanceID = function(self, quality, attr)
      return grow(self, quality == 9 and 8 or quality, attr)
    end
    local data = require('GameData/EquipData')
    local canUse = assert(data.IsEquipCanUseGem)
    data.IsEquipCanUseGem = function(self, equip)
      if equip and equip.iStarLvl == 9 and (tonumber(equip.iExclusiveEffectId) or 0) > 0 then
        local view = {}
        for key, value in pairs(equip) do view[key] = value end
        view.iQuality = 8
        return canUse(self, view)
      end
      return canUse(self, equip)
    end
    _G.__WOR_EXCLUSIVE_EQUIPMENT_GEMS = {version=1}
  end
end
