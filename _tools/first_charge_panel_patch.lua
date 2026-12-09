do
  if not rawget(_G, '__WOR_FIRST_CHARGE_PANEL') then
    local state = {version = 1}
    local function heroConfig(id)
      id = tonumber(id)
      if not id or id <= 0 then return nil end
      local cfg = CData_Unit:GetValue_ByID(id)
      if not cfg or cfg:GetError() then return nil end
      local common, skills = cfg.m_HeroSkillNotLevelupList, cfg.m_HeroSkillLevelupList
      if not common or not tonumber(common[0]) or common[0] <= 0 or
         not skills or not tonumber(skills.Length) then return nil end
      return cfg
    end
    function state.available()
      local activity = mtActivityData()
      if not activity:CheckFirstChargeData() then return false end
      local hero, rewards = activity:GetFirstChargeRewards()
      return heroConfig(hero) ~= nil and type(rewards) == 'table'
    end
    local shelves = require('UI/Services/Shop/Service_Shop_Shelf')
    local show = assert(shelves.IsShopShelfShow)
    shelves.IsShopShelfShow = function(shelf, ...)
      if shelf and tonumber(shelf.Id) == 1101 and not state.available() then
        return false
      end
      return show(shelf, ...)
    end
    for _, name in ipairs({'Panel_ShopShelf_FirstCharge', 'Panel_ShopShelf_FirstCharge2'}) do
      local panel = require('UI/Panels/Shop/' .. name)
      local afterInit = assert(panel._OnAfterInit)
      panel._OnAfterInit = function(self, ...)
        -- SetActive(false) in the native ctor does not cancel async initialization.
        if not self.m_ProductData or not heroConfig(self.m_HeroBaseId) or
           type(self.m_ItemRewards) ~= 'table' or not state.available() then
          self:SetActive(false)
          state.skipped = (state.skipped or 0) + 1
          return
        end
        return afterInit(self, ...)
      end
    end
    _G.__WOR_FIRST_CHARGE_PANEL = state
  end
end
