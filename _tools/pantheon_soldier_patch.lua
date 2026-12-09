-- The shipped UI/costs contain branches 105/106 but base/effect tables omit
-- them. Offline compatibility uses existing HP/ATK curves, soldier-only.
do
  if not rawget(_G,'__WOR_PANTHEON_SOLDIER') then
    local state={}
    _G.__WOR_PANTHEON_SOLDIER=state
    local ok,err=pcall(function()
      local baseAgent=CData_BeastBase
      local getBase=assert(baseAgent.GetValue_ById)
      local getAll=assert(baseAgent.GetAll)
      local effects=CData_BeastAttrEffect
      local getEffect=assert(effects.GetValue_ByBeastAttributeIdAndLevel)
      local getLevels=assert(effects.GetValue_ByBeastAttributeId)
      local baseCache,levelCache={},{}
      local function array(values)
        local result={}
        for i,value in ipairs(values) do result[i-1]=value end
        return setmetatable(result,{__index=function(_,key) if key=='Length' then return #values end end})
      end
      local function adaptedBase(cfg)
        if not cfg or cfg:GetError() or tonumber(cfg.m_Id)~=1 then return cfg end
        if baseCache[1] then return baseCache[1] end
        local ids=string.split(cfg.m_AttributeID,',')
        for _,id in ipairs(ids) do if tonumber(id)==105 then return cfg end end
        local names=string.split(cfg.m_mAttributeName,',')
        local icons=string.split(cfg.m_AttributeIcon,',')
        local sources=string.split(cfg.m_SourceIcon,';')
        local view={m_AttributeID=cfg.m_AttributeID..',105,106',
          m_mAttributeName=cfg.m_mAttributeName..',\u{9b54}\u{5175}\u{751f}\u{547d},\u{9b54}\u{5175}\u{653b}\u{51fb}',
          m_AttributeIcon=cfg.m_AttributeIcon..',Beast_icon_position_05,Beast_icon_position_06',
          m_SourceIcon=cfg.m_SourceIcon..';'..tostring(sources[1])..';'..tostring(sources[1]),
          GetError=function() return false end}
        baseCache[1]=setmetatable(view,{__index=cfg})
        return baseCache[1]
      end
      local function adaptedLevels(aid)
        if levelCache[aid] then return levelCache[aid] end
        local source,stat=aid==105 and 101 or 102,aid==105 and 19 or 13
        local result={}
        for level=1,40 do
          local original=getEffect(effects,source,level)
          assert(original and not original:GetError(),'Missing source Pantheon curve')
          local pairs={}
          for index=0,original.m_Attributes.Length-1 do
            local pair=original.m_Attributes[index]
            if pair[0]==stat then pairs[#pairs+1]=array({stat,pair[1]}) end
          end
          result[level]={m_BeastAttributeId=aid,m_Level=level,m_PropertyType=BeastPropertyAddType.Soldier,
            m_Attributes=array(pairs),GetError=function() return false end}
        end
        levelCache[aid]=result
        return result
      end
      baseAgent.GetValue_ById=function(self,id,...)
        return adaptedBase(getBase(self,id,...))
      end
      baseAgent.GetAll=function(self,...)
        local rows={}
        for k,v in pairs(getAll(self,...)) do rows[k]=adaptedBase(v) end
        return rows
      end
      effects.GetValue_ByBeastAttributeId=function(self,aid,...)
        if aid==105 or aid==106 then
          local original=getEffect(self,aid,1)
          if not original or original:GetError() then return adaptedLevels(aid) end
        end
        return getLevels(self,aid,...)
      end
      effects.GetValue_ByBeastAttributeIdAndLevel=function(self,aid,level,...)
        local original=getEffect(self,aid,level,...)
        if (aid==105 or aid==106) and level>=1 and level<=40
            and (not original or original:GetError()) then return adaptedLevels(aid)[level] end
        return original
      end
      state.installed=true
    end)
    if not ok then state.error=tostring(err) end
  end
end

-- A false daily-claimed flag alone does not mean a gift is unlocked.
do
  if not rawget(_G,'__WOR_PANTHEON_GIFT_GATE') then
    local state={}
    _G.__WOR_PANTHEON_GIFT_GATE=state
    local ok,err=pcall(function()
      local class=getmetatable(mtPlayerData()).__index
      local taken=assert(class.IsDeityBeastGetReward)
      local function unlocked(self,bid)
        local cfg=CData_BeastEvent:GetValue_ById(bid)
        if not cfg or cfg:GetError() then return false end
        local ids=string.split(cfg.m_EventID,';')
        local levels=string.split(cfg.m_Level,',')
        local total=self:GetBeastLevel(bid)
        for index,value in ipairs(ids) do
          local id,threshold=tonumber(value),tonumber(levels[index])
          if id and threshold and total>=threshold then
            local effect=CData_BeastEventEffect:GetValue_ById(id)
            if effect and not effect:GetError() and effect.m_Type==1 then return true end
          end
        end
        return false
      end
      class.IsDeityBeastGetReward=function(self,bid)
        if not unlocked(self,bid) then return true end
        return taken(self,bid)
      end
      state.unlocked=unlocked
      local upgrade=assert(class._HandlerMessage_Beast_AttrLevelUp_SC)
      class._HandlerMessage_Beast_AttrLevelUp_SC=function(self,msg,...)
        local result=table.pack(upgrade(self,msg,...))
        EventCenter:Broadcast(EventDefine.DeityBeast_RefreshBoxStatus)
        return table.unpack(result,1,result.n)
      end
      state.installed=true
    end)
    if not ok then state.error=tostring(err) end
  end
end
