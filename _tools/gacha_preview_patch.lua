do
  if not rawget(_G,'__WOR_GACHA_PREVIEW') then
    local state={ids={},originals={}}
    _G.__WOR_GACHA_PREVIEW=state
    for _,id in ipairs({__POOL_IDS__})do state.ids[id]=true end
    local ok,why=pcall(function()
      local activity=mtActivityData()
      local cls=activity.class
      local function selected(value)
        local id=value
        if type(value)=='table'then id=value.PoolId or value.m_PoolId or value.iPoolId end
        return state.ids[tonumber(id)]==true
      end
      for _,name in ipairs({'_IsPoolValid','_IsPoolUnderLimitNum','_IsPoolUnlock',
                            '_IsLotteryPoolValid','_IsLotteryPoolUnderLimitNum','_IsLotteryPoolUnlock'})do
        local original=cls[name]
        assert(type(original)=='function','Missing preview predicate '..name)
        state.originals[name]=original
        cls[name]=function(self,value,...)
          if selected(value)then return true end
          return original(self,value,...)
        end
      end
      local remove=assert(cls._GetNeedRemovePool)
      state.originals._GetNeedRemovePool=remove
      cls._GetNeedRemovePool=function(self,...)
        local result=remove(self,...)
        local kept={}
        for id,row in pairs(result or {})do if not selected(id)then kept[id]=row end end
        return kept
      end
      state.installed=true
    end)
    if not ok then state.error=tostring(why) end
  end
end
