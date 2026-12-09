"""Open native dismissal and keep recycled roster cards bound to their heroes."""
LUA = r"""
if not _G.__WOR_HERO_ROSTER_BIND then
  local ok, list = pcall(require, 'UI/Widgets/CharactorMain/CharactorMainEx_HeroList')
  if ok and type(list) == 'table' and type(list._OnBindCharactorCard) == 'function' then
    local original = list._OnBindCharactorCard
    local fields = {'iHeroId','iBaseId','iLevel','iStarLevel','iSublimLevel',
                    'iAwakeningFlag','iSkinId','uiHeroShapeId','m_ItemId','m_Quality',
                    'iPower','iCost','bLike'}
    local function identity(data)
      if type(data) ~= 'table' then return tostring(data) end
      local values = {}
      for i, field in ipairs(fields) do values[i] = tostring(data[field]) end
      values[#values+1] = tostring(data.config and data.config.m_Quality)
      return table.concat(values, '|')
    end
    list._OnBindCharactorCard = function(self, cache, go, index, data)
      local id = go.transform:GetInstanceID()
      local key = identity(data)
      local bound = self.__WOR_HeroCardBindings
      if not bound then bound = {}; self.__WOR_HeroCardBindings = bound end
      local dirty = self.m_InfinityGridDirtyMap
      local changed = bound[id] ~= key
      -- A red-point-only rebind is safe only while the same visual data owns
      -- the recycled cell. Deletion, sorting and new draws can change that owner.
      if changed and dirty and dirty.RedPoint then self.m_InfinityGridDirtyMap = nil end
      local result = table.pack(pcall(original, self, cache, go, index, data))
      self.m_InfinityGridDirtyMap = dirty
      if not result[1] then error(result[2], 0) end
      bound[id] = key
      return table.unpack(result, 2, result.n)
    end
    local form = package and package.loaded and package.loaded['UI/Form_CharactorMain']
    if type(form) == 'table' and form._OnBindCharactorCard == original then
      form._OnBindCharactorCard = list._OnBindCharactorCard
    end
    _G.__WOR_HERO_ROSTER_BIND = true
  end
end
if _G.__WOR_HERO_DISMISS_OPEN then return 'state=already' end
local ok, result = pcall(function()
  local hero = mtHeroData()
  local cls = getmetatable(hero).__index
  if type(cls) ~= 'table' or type(cls.IsLayOffHeroTurnOn) ~= 'function' then
    return 'state=wait;reason=hero-class-missing'
  end
  cls.IsLayOffHeroTurnOn = function(self) return true end
  _G.__WOR_HERO_DISMISS_OPEN = true
  return 'patched=hero-dismiss-open'
end)
if not ok then return 'error=' .. tostring(result) end
return result
"""
