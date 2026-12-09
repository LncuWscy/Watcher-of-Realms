do
  local previous = rawget(_G, '__WOR_LOTTERY_METADATA')
  if not previous or (tonumber(previous.version) or 0) < 2 then
    local state = {version=2}
    _G.__WOR_LOTTERY_METADATA = state
    local ok, why = pcall(function()
      local agent = assert(CData_Lottery)
      local original = assert(agent.GetValue_ByID)
      state.original = original
      local function activityPool(id)
        local a = mtActivityData()
        return a and a.m_ActData54 and a.m_ActData54.pool
          and a.m_ActData54.pool[tonumber(id)]
      end
      -- 49055 is a locally reconstructed pool.  The official CData row and
      -- the UI prefab exist in this client, but older activity adapters can
      -- omit LotteryBG/FactionHeroShow while still showing the right-side UP
      -- cards.  Keep the decoded values here as a deterministic fallback.
      local COVER_OVERRIDES = {
        [49055] = {
          bg='Panel_LotteryFaction_LimitUp_Lord_Ingrid_02',
          heroes={2369,2266},
        },
      }
      local function poolView(id)
        local pool = activityPool(id) or {}
        local override = COVER_OVERRIDES[tonumber(id)]
        local bg = pool.LotteryBG
        if (not bg or bg=='') and override then bg=override.bg end
        local heroes = pool.factionHeroShow
        if (not heroes or #heroes==0) and override then heroes=override.heroes end
        return pool, bg, heroes or {}
      end
      local function array(values)
        local result = {}
        for i, value in ipairs(values) do result[i-1]=tonumber(value) end
        -- Native table.getn counts pairs, including a literal Length key.
        return setmetatable(result,{__index=function(_,key)
          if key=='Length' then return #values end
        end})
      end
      local function upIds(pool)
        local ids, seen = {}, {}
        for _, value in ipairs(pool.factionHeroShow or {}) do
          local id=tonumber(value)
          if id and id>0 and not seen[id] then
            ids[#ids+1]=id; seen[id]=true
          end
        end
        if #(pool.LimitChooseHeroList or {})>0 then
          local chosen=tonumber(mtActivityData():GetSelectHeroId(pool.PoolId)) or 0
          if chosen>0 and not seen[chosen] then ids[#ids+1]=chosen end
        end
        return ids
      end
      state.upIds = upIds
      local playerClass=mtPlayerData().class
      local chooseResponse=assert(playerClass.HandlerMessage_Lottery_ChooseUpHero_SC)
      state.chooseResponse=chooseResponse
      playerClass.HandlerMessage_Lottery_ChooseUpHero_SC=function(self,msg,code)
        if tonumber(code)~=0 then return end
        local previous=self.m_mLotteryNum[msg.iPoolId] or {}
        local response={}
        for key,value in pairs(msg) do response[key]=value end
        response.iPoolId=msg.iPoolId
        response.iHeroBaseId=msg.iHeroBaseId or 0
        -- Native 10712 contains only pool/hero IDs. Its old handler still
        -- writes draw counters; retain them instead of defaulting to zero.
        for _,key in ipairs({'iLotteryNum','iLeftTenNum','iGetMaxStar'}) do
          response[key]=previous[key] or 0
        end
        return chooseResponse(self,response,code)
      end
      local faction=require('UI/Widgets/Lottery/Panel_LotteryFaction')
      local refreshChoice=assert(faction.RefreshSelectHeroAndShowEffect)
      state.refreshChoice=refreshChoice
      faction.RefreshSelectHeroAndShowEffect=function(self,...)
        if self.m_LotteryCfg then
          self.m_LotteryCfg=agent:GetValue_ByID(self.m_LotteryCfg.m_ID)
        end
        return refreshChoice(self,...)
      end
      local activityClass=mtActivityData().class
      local detailConfig=assert(activityClass.GetLotteryPoolDetailCfg)
      state.detailConfig=detailConfig
      activityClass.GetLotteryPoolDetailCfg=function(self,id,...)
        local modules,count=detailConfig(self,id,...)
        local pool=activityPool(id)
        if not pool or #(pool.LimitChooseHeroList or {})==0 then return modules,count end
        local selected=tonumber(self:GetSelectHeroId(id)) or 0
        local name=selected>0 and mtHeroData():GetHeroCfg(selected).m_mName or '未选择'
        local result={}
        for key,module in pairs(modules) do
          local row={}
          for field,value in pairs(module) do row[field]=value end
          if row.iType==2 then row.sContent=row.sContent..'\n当前自选UP：'..name..'。' end
          result[key]=row
        end
        return result,count
      end
      local upList=require('UI/Widgets/Lottery/LotteryDetail_UpHeroListItem')
      local refreshUp=assert(upList.RefreshUpHeroListItem)
      state.refreshUp=refreshUp
      upList.RefreshUpHeroListItem=function(self,...)
        local result=table.pack(refreshUp(self,...))
        for _,row in ipairs(self.m_UpHeroListItem or {}) do
          if row.m_Des_Text then SetGraphicColor(row.m_Des_Text,0.85,0.85,0.85,1) end
        end
        return table.unpack(result,1,result.n)
      end
      local detail=require('UI/Form_LotteryDetail')
      local groupHeroes=assert(detail._GetHeroListFromGroup)
      state.groupHeroes=groupHeroes
      detail._GetHeroListFromGroup=function(self,groups,...)
        local pool=activityPool(self.m_LotteryId)
        for _,module in pairs(pool and pool.mDetailCfg or {}) do
          if module.iType==99 and module.sTitle=='wor-roster-v1' then
            local result,seen={},{}
            for _,value in ipairs(string.split(module.sContent,',')) do
              local id=tonumber(value)
              if id and id>0 and not seen[id] then
                result[#result+1]=id; seen[id]=true
              end
            end
            if #result>0 then return result end
          end
        end
        return groupHeroes(self,groups,...)
      end
      agent.GetValue_ByID = function(self, id, ...)
        local cfg=original(self,id,...)
        local pool, bg, factionHeroes=poolView(id)
        if not cfg or cfg:GetError() or not bg or bg=='' then return cfg end
        local ids=upIds(pool)
        if #ids==0 then ids=factionHeroes end
        local limited={}
        for _, hero in ipairs(ids) do limited[#limited+1]=hero..',0;' end
        local cfgHeroes=cfg.m_FactionHeroShow or {}
        local cfgLen=tonumber(cfgHeroes.Length) or 0
        local sameSlots=cfgLen==#factionHeroes
        if sameSlots then
          for i, hero in ipairs(factionHeroes) do
            if tonumber(cfgHeroes[i-1])~=tonumber(hero) then sameSlots=false;break end
          end
        end
        local tags={}
        local allTags=true
        for _,hero in ipairs(factionHeroes) do
          local tag
          for index=0,cfgLen-1 do
            if tonumber(cfgHeroes[index])==tonumber(hero) then tag=cfg.m_HeroTag[index];break end
          end
          if tag==nil then allTags=false;break end
          tags[#tags+1]=tag
        end
        -- The legacy activity adapter mutates cover IDs but leaves the old
        -- badge array behind. This artwork is Aracha left, Cassiel right.
        local artworkTags
        if pool.LotteryBG=='Panel_LotteryFaction_LimitUp_Lord_Cassiel'
          or pool.LotteryBG=='Panel_LotteryFaction_LimitUp_Lord_Sergei_01' then
          artworkTags={1,2}
        end
        local view={
          m_LotteryBG=bg,
          -- Form_Lottery uses this same prefab name for the center cover.
          m_LotteryBoxPrefab=bg,
          m_FactionHeroShow=array(factionHeroes),
          m_LimitedHeroPool=table.concat(limited),
          m_LimitedQualityPool=pool.limitedQualityPool or '',
          m_HeroTag=artworkTags and array(artworkTags)
            or (sameSlots and cfg.m_HeroTag or array(allTags and tags or pool.heroTag or {})),
          GetError=function() return cfg:GetError() end,
        }
        -- Keep the standard sacred entry alongside its rotating UP event.
        -- Other native replacement rules and all unlock predicates stay intact.
        if activityPool(30) and cfg.m_OverwrittenPoolID then
          local overwritten={}
          for _,value in pairs(string.split(cfg.m_OverwrittenPoolID,';')) do
            if tonumber(value)~=30 then overwritten[#overwritten+1]=value end
          end
          view.m_OverwrittenPoolID=table.concat(overwritten,';')
        end
        -- Keep short official category titles; long event names belong in
        -- the activity/detail data, not in a narrow summon navigation tab.
        if pool.sTitle and utf8.len(pool.sTitle)<=10 then
          view.m_mLotteryName=pool.sTitle
        end
        if #(pool.LimitChooseHeroList or {})>0 then
          view.m_LimitedSpecialPool=LotterySpecialType.selectPool
        else
          view.m_LimitedSpecialPool=0
        end
        return setmetatable(view,{__index=cfg})
      end
      -- Form_Lottery may have built m_CurrentPool before the runtime patch is
      -- injected.  Refresh the already-created object so reopening the page is
      -- not required to see the decoded cover.
      local function applyCurrent(form)
        if not form then return end
        local current=form.m_CurrentPool
        local id=tonumber(form.m_LotteryId or (current and current.m_PoolId))
        if not id then return end
        local cfg=agent.GetValue_ByID(agent,id)
        if not cfg then return end
        if current then
          -- Native summon buttons read m_LotteryCfg.m_cfg. Keep the pool
          -- wrapper here; assigning the raw CData row breaks every draw click.
          current.m_cfg=cfg
          form.m_LotteryCfg=current
          current.m_LotteryBG=cfg.m_LotteryBG
          current.m_LotteryBoxPrefab=cfg.m_LotteryBoxPrefab or cfg.m_LotteryBG
          current.m_FactionHeroShow=cfg.m_FactionHeroShow
          current.m_vFactionHeroShow=cfg.m_FactionHeroShow
          current.m_LimitedHeroPool=cfg.m_LimitedHeroPool
          current.m_LimitedQualityPool=cfg.m_LimitedQualityPool
          current.m_HeroTag=cfg.m_HeroTag
        end
      end
      state.applyCurrent=applyCurrent
      local lotteryForm=require('UI/Form_Lottery')
      local originalRefresh=lotteryForm.RefreshLotteryContent
      if type(originalRefresh)=='function' then
        lotteryForm.RefreshLotteryContent=function(self,...)
          applyCurrent(self)
          return originalRefresh(self,...)
        end
      end
      local originalBoxes=lotteryForm._RefreshLotteryBoxes
      local function refreshBoxes(self)
        if type(originalBoxes)=='function' then
          return originalBoxes(self)
        end
      end
      local originalActive=lotteryForm.OnActive
      if type(originalActive)=='function' then
        lotteryForm.OnActive=function(self,...)
          local result=table.pack(originalActive(self,...))
          applyCurrent(self)
          pcall(refreshBoxes,self)
          return table.unpack(result,1,result.n)
        end
      end
      local originalUpdate=lotteryForm._OnUpdatePoolList
      if type(originalUpdate)=='function' then
        lotteryForm._OnUpdatePoolList=function(self,...)
          local result=table.pack(originalUpdate(self,...))
          applyCurrent(self)
          pcall(refreshBoxes,self)
          return table.unpack(result,1,result.n)
        end
      end
      state.installed=true
    end)
    if not ok then state.error=tostring(why) end
  end
end

do
  local previous=rawget(_G,'__WOR_GOT_CHOOSE_FIX')
  if not previous or (tonumber(previous.version) or 0)<1 then
    local state={version=1}
    _G.__WOR_GOT_CHOOSE_FIX=state
    local ok,why=pcall(function()
      local poolId=29882
      local faction=require('UI/Widgets/Lottery/Panel_LotteryFaction')
      local function isTarget(self)
        return self.m_LotteryCfg and tonumber(self.m_LotteryCfg.m_ID)==poolId
      end
      local function locked()
        return (tonumber(mtPlayerData():GetLotterUseNum(poolId)) or 0)>0
          and (tonumber(mtActivityData():GetSelectHeroId(poolId)) or 0)>0
      end
      local function active(go,value) if go then go:SetActive(value) end end
      local function refresh(self)
        if not isTarget(self) then return end
        local selected=tonumber(mtActivityData():GetSelectHeroId(poolId)) or 0
        active(self.m_GOTSelect,selected<=0)
        active(self.m_BtnSeclectHero,selected<=0)
        active(self.m_BtnRefresh,selected>0 and not locked())
        active(self.m_starSalling,selected<=0)
        active(self.m_HeroHead,selected>0)
        if selected>0 and self.m_Image_herohead_Image then
          local skinId=mtHeroData():GetHeroSkinID(selected)
          local skin=skinId and CData_Skin:GetValue_BySkinId(skinId)
          if skin and not skin:GetError() then
            -- The CN prefab ships its intermediate portrait mask disabled.
            local t=self.m_Image_herohead_Image.transform
            if t and t.parent then t.parent.gameObject:SetActive(true) end
            self.m_Image_herohead_Image.enabled=true
            self.m_Image_herohead_Image:SetAtlasSprite('Atlas_HeroCard',skin.m_HeroHead)
          end
        end
      end
      state.refresh=refresh
      for _,name in ipairs({'_RefreshSelectHero','_RefreshHeroShow'}) do
        local original=assert(faction[name])
        faction[name]=function(self,...)
          local result=table.pack(original(self,...))
          refresh(self)
          return table.unpack(result,1,result.n)
        end
      end
      for _,name in ipairs({'OnGOTSelectClicked','OnBtnSeclectHeroClicked','OnBtnRefreshClicked'}) do
        local original=assert(faction[name])
        faction[name]=function(self,...)
          if isTarget(self) and locked() then return end
          return original(self,...)
        end
      end
      local choose=require('UI/Lottery/Form_ChooseHero')
      local confirm=assert(choose._OnBtnConfirmClicked)
      choose._OnBtnConfirmClicked=function(self,...)
        if tonumber(self.m_LotteryId)==poolId and locked() then return self:Hide() end
        return confirm(self,...)
      end
      state.installed=true
    end)
    if not ok then state.error=tostring(why) end
  end
end
