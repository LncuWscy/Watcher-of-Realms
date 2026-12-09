do
  if not rawget(_G, '__WOR_QUICK_STAR_BATCH') then
    local hero = mtHeroData()
    local meta = getmetatable(hero)
    local cls = meta and meta.__index or hero
    local original = cls.ShowQuickStarUp
    assert(type(original) == 'function', 'quick star entry missing')
    cls.ShowQuickStarUp = function(self, ...)
      -- Keep the actual feature gate; use the native selectable batch form
      -- once it is open instead of requiring a second legacy stage gate.
      if self:IsQuickUPStarFuncUnLock() then
        return ShowUI(UIDefines.ID_FORM_QUICKUPSTARPRO, ...)
      end
      return original(self, ...)
    end
    _G.__WOR_QUICK_STAR_BATCH = {original=original, installed=true}
  end
end
