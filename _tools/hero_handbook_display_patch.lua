do
  if not rawget(_G, '__WOR_HANDBOOK_2422_NAME') then
    local function fallback(cfg, field)
      if cfg and not cfg:GetError() and (cfg[field] == '******' or cfg[field] == '') then
        cfg[field] = '蒙面怪客'
      end
      return cfg
    end
    local unitGetter = CData_Unit.GetValue_ByID
    local itemGetter = CData_Item.GetValue_ByItemId
    CData_Unit.GetValue_ByID = function(self, id, ...)
      local cfg = unitGetter(self, id, ...)
      if tonumber(id) == 2422 then return fallback(cfg, 'm_mName') end
      return cfg
    end
    CData_Item.GetValue_ByItemId = function(self, id, ...)
      local cfg = itemGetter(self, id, ...)
      if tonumber(id) == 20422 then return fallback(cfg, 'm_mItemName') end
      return cfg
    end
    _G.__WOR_HANDBOOK_2422_NAME = true
  end
end
