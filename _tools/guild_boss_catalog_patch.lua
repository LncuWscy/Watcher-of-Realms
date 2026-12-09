do
  if not rawget(_G, '__WOR_GUILD_BOSS_CATALOG') then
    local root = tostring(CS.UnityEngine.Application.dataPath) .. '/../'
    local source = tostring(CS.System.IO.File.ReadAllText(root .. '_tools/guild_boss_catalog_data.lua'))
    local definitions = assert(load(source, 'GuildBossCatalogData', 't', {}))()
    local prepared, journal = {}, {}
    local state = {version = 2, added = {}}
    local function array(values)
      local kind = typeof(CS.System.Int32)
      if type(values[1]) == 'table' then
        kind = CS.System.Array.CreateInstance(kind, 0):GetType()
      end
      local result = CS.System.Array.CreateInstance(kind, #values)
      for i, value in ipairs(values) do
        result[i - 1] = type(value) == 'table' and array(value) or value
      end
      return result
    end
    -- Native documents can reload after login. Check for missing rows on each read.
    for name, definition in pairs(definitions) do
      local target = assert(_G['CData_' .. name])
      local id = definition.m_ID
      do
        local row = {GetError = function() return false end}
        for field, value in pairs(definition) do
          row[field] = type(value) == 'table' and array(value) or value
        end
        for _, field in ipairs({'m_mName', 'm_mDifficulty'}) do
          local key = name .. '_' .. field:sub(3) .. '_' .. tostring(id)
          local text = CS.LanguageMgr.GetLanguageValue(0, key)
          assert(text and tostring(text) ~= '' and tostring(text) ~= '******', 'Missing boss text: ' .. key)
          row[field] = tostring(text)
        end
        for i = 0, (type(row.m_StageID) == 'number' and 0 or row.m_StageID.Length - 1) do
          local sid = type(row.m_StageID) == 'number' and row.m_StageID or row.m_StageID[i]
          assert(not CData_Stage:GetValue_ByStageId(sid):GetError(), 'Missing boss stage ' .. tostring(sid))
        end
        prepared[#prepared + 1] = {name = name, target = target, id = id, row = row,
          get = target.GetValue_ByID, all = target.GetAll}
      end
    end
    state.rollback = function()
      for i = #journal, 1, -1 do
        local entry = journal[i]
        rawset(entry.target, entry.key, entry.value)
      end
      _G.__WOR_GUILD_BOSS_CATALOG = nil
    end
    local function put(target, key, value)
      journal[#journal + 1] = {target = target, key = key, value = rawget(target, key)}
      rawset(target, key, value)
    end
    for _, entry in ipairs(prepared) do
      put(entry.target, 'GetValue_ByID', function(self, id, ...)
        local native = entry.get(self, id, ...)
        if tonumber(id) == entry.id and (not native or native:GetError()) then
          state.added[entry.name] = entry.id
          return entry.row
        end
        return native
      end)
      put(entry.target, 'GetAll', function(self, ...)
        local rows = entry.all(self, ...)
        local native = rows[entry.id]
        if not native or native:GetError() then
          put(rows, entry.id, entry.row)
          state.added[entry.name] = entry.id
        end
        return rows
      end)
      entry.target:GetAll(true)
    end
    _G.__WOR_GUILD_BOSS_CATALOG = state
    for _, pair in ipairs({{UIDefines.ID_FORM_UNIONBOSS, 'BossBase'},
                          {UIDefines.ID_FORM_UNIONWEEKBOSS, 'NewBossBase'}}) do
      local form = GetUIInstanceLua(pair[1])
      local left = form and form.m_UnionBossLeft
      if left then
        left.m_BossBaseCfg = _G['CData_' .. pair[2]]:GetAll(true)
        if form:IsActive() then left:Refresh() end
      end
    end
  end
end
