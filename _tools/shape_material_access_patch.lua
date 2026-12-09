do
  if not rawget(_G, '__WOR_SHAPE_MATERIAL_ACCESS') then
    local state = {version=1, installed=false}
    _G.__WOR_SHAPE_MATERIAL_ACCESS = state
    local ok, why = pcall(function()
      local function isShapeMaterial(id)
        id = tonumber(id) or 0
        return id >= 70000 and id <= 70045
      end

      local function decorate(cfg, id)
        if isShapeMaterial(id) and cfg and (not cfg.GetError or not cfg:GetError()) then
          cfg.m_AccessSource = '0,20608;'
        end
        return cfg
      end

      -- CData_Item is available during the initial login patch on every
      -- supported client, so install this path before the UI modules load.
      if CData_Item and type(CData_Item.GetValue_ByItemId) == 'function' then
        local dataGetter = CData_Item.GetValue_ByItemId
        state.originalGetValueByItemId = dataGetter
        CData_Item.GetValue_ByItemId = function(self, id, ...)
          return decorate(dataGetter(self, id, ...), id)
        end
      end

      -- The legacy Item table has no m_AccessSource for hero-shape tokens.
      -- Use the same native stage route as the regular item-access panel;
      -- unlike a nil/empty route, it produces a valid, renderable get-way row.
      if type(mtItemData) == 'function' then
        local itemOk, itemData = pcall(mtItemData)
        local itemMeta = itemOk and itemData and getmetatable(itemData)
        local itemClass = itemMeta and itemMeta.__index
        if type(itemClass) == 'table' and type(itemClass.GetItemCfgById) == 'function' then
          local getCfg = itemClass.GetItemCfgById
          state.originalGetItemCfgById = getCfg
          itemClass.GetItemCfgById = function(self, id, ...)
            return decorate(getCfg(self, id, ...), id)
          end
        end
      end
      state.installed = state.originalGetValueByItemId ~= nil
        or state.originalGetItemCfgById ~= nil
      assert(state.installed, 'Item config accessors unavailable')
    end)
    if not ok then state.error = tostring(why) end
  end
end
