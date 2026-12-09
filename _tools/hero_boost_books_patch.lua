do
  if not rawget(_G, '__WOR_BOOST_BOOKS') then
    local state = {}
    local ok, err = pcall(function()
      local hd = mtHeroData()
      local cls = getmetatable(hd).__index
      local send = cls.SendMessage_Hero_DirectStarLevelUp
      assert(type(send) == 'function', 'direct level sender missing')
      cls.SendMessage_Hero_DirectStarLevelUp = function(self, heroId, ...)
        state.pending = heroId
        return send(self, heroId, ...)
      end
      state.refresh = function(hero)
        if not hero or hero.iHeroId ~= state.pending then return end
        state.pending = nil
        local main = require('UI/Form_CharactorMain')
        local form = GetUIInstanceLua(main.GetID())
        if not form or not form:IsActive() then return end
        local selected = form.m_SelectHeroData
        if not selected or selected.iHeroId ~= hero.iHeroId then return end
        -- DirectStar broadcasts only StarUp. Rebind the open level panel and
        -- its cards as well, using the hero already received in the pre-push.
        form:_OnHeroLevelUp(hero, true)
        form:_RefreshHeroSelect(hero)
        state.lastHero = hero.iHeroId
        state.lastLevel = hero.iLevel
        state.lastStar = hero.iStarLevel
      end
      state.handle = EventCenter:AddListener(EventDefine.Charactor_HeroStarUp,
        function(hero)
          local success, reason = pcall(state.refresh, hero)
          if not success then state.error = tostring(reason) end
        end, state)
      state.installed = true
    end)
    if not ok then state.error = tostring(err) end
    _G.__WOR_BOOST_BOOKS = state
  end
end
