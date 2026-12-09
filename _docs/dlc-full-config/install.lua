-- Apply one prepared DLC runtime without reconstructing live player-data singletons.
return function(plan,globals)
  globals=globals or _G
  assert(not globals.__WOR_DLC_RUNTIME,'A DLC runtime is already installed')
  plan.prepareUI()
  local env=plan.environment
  local function prototype(object)
    local meta=getmetatable(object)
    return meta and type(meta.__index)=='table' and meta.__index or object
  end
  local player=assert(globals.mtDLCData())
  local manager=assert(globals.mtSLGDLCEventManager())
  local targets={
    {target=prototype(player),source=plan.data},
    {target=globals.require('SLGDLC/EventData/SLGDLCBattleEventData'),source=plan.battle},
    {target=globals.require('SLGDLC/EventData/SLGDLCFinalBossEventData'),source=plan.boss},
    {target=globals.require('UI/DLC/SLGDLCEventUIUtil'),source=plan.uiUtil},
  }
  for path,definition in pairs(plan.prepareEvents()) do
    targets[#targets+1]={target=globals.require(path),source=definition}
  end
  local stage=prototype(assert(globals.mtStageData()))
  assert(type(stage.GetBaseStartChallengeInfo)=='function','Missing legacy stage request builder')
  assert(type(manager.CreateEventData)=='function','Missing DLC event factory')
  assert(type(globals.EventDefine.GetEventID)=='function','Missing event allocator')
  local network=assert(globals.mtNetworkManager())
  assert(type(network.AddNetworkEventListener)=='function' and type(network.mNetworkEventCallTable)=='table',
    'Native network callback registry unavailable')
  assert(network.mNetworkEventCallTable[30944]==nil,'Secret sweep handler is already registered')
  local protocol=assert(plan.protocol,'DLC protocol must be prepared before installation')
  local byId,byType=assert(network.proto_lookup_id2type),assert(network.proto_lookup_type2id)
  local bindings={}
  for name,id in pairs(protocol) do
    if type(name)=='string' and name:sub(1,6)=='CmdId_' then
      bindings[#bindings+1]={id=id,kind=assert(protocol['Cmd'..name:sub(6)])}
    end
  end
  local journal,undo={},{}
  local function put(target,key,value)
    journal[#journal+1]={target=target,key=key,value=rawget(target,key)}
    rawset(target,key,value)
  end
  local function graft(target,source)
    assert(type(target)=='table' and type(source)=='table','Invalid DLC method target')
    for key,value in pairs(source) do
      if type(value)=='function' and key~='new' and key~='ctor' and key~='_Reset' then put(target,key,value) end
    end
  end
  local function installOptionCosts(path,tableName,idGetter)
    local target=globals.require(path)
    local previousList=assert(target.GetOptionList)
    local previousEnough=assert(target.HasEnoughStaminaForOption)
    local tableData=assert(plan.configuration.tables[tableName])
    local rows={}
    for _,row in ipairs(tableData.rows) do rows[row[tableData.keys[1]]]=row end
    local function costs(self,index)
      local row=rows[idGetter(self)]
      if not row then return nil end
      local result={}
      for segment in tostring(row['m_Cost'..tostring(index)] or ''):gmatch('[^;]+') do
        local id,count=segment:match('^(%d+),(%d+)$')
        id,count=tonumber(id),tonumber(count)
        assert(id and id>0 and count and count>0,'Invalid DLC option cost')
        result[id]=(result[id] or 0)+count
      end
      return result
    end
    put(target,'GetOptionList',function(self,...)
      local options=previousList(self,...)
      for i,option in ipairs(options or {}) do
        local values=costs(self,option.index or i)
        local ids,labels={},{}
        for id in pairs(values or {}) do if id~=233 then ids[#ids+1]=id end end
        table.sort(ids)
        for _,id in ipairs(ids) do
          local cfg=globals.mtItemData():GetItemCfgById(id)
          labels[#labels+1]=tostring(values[id])..' '..tostring(cfg and cfg.m_mItemName or id)
        end
        if #labels>0 then
          option._dlcCostText=option._dlcCostText or option.text
          option.text=tostring(option._dlcCostText)..' ('..table.concat(labels,', ')..')'
        end
      end
      return options
    end)
    put(target,'HasEnoughStaminaForOption',function(self,index,...)
      local values=costs(self,index)
      for id,count in pairs(values or {}) do
        if (tonumber(globals.mtItemData():GetItemNumById(id)) or 0)<count then return false end
      end
      return previousEnough(self,index,...)
    end)
  end
  local installed={revision=1,status='installing',plan=plan}
  installed.rollback=function()
    for i=#undo,1,-1 do pcall(undo[i]) end
    for i=#journal,1,-1 do
      local entry=journal[i];rawset(entry.target,entry.key,entry.value)
    end
    installed.status='rolled_back';plan.status='prepared_not_installed'
  end
  local materialized={}
  local function materialize(definition)
    if materialized[definition] then return materialized[definition] end
    local base=definition.super
    if base and plan.definitions[base.__cname]==base then base=materialize(base) end
    local actual=globals.class(definition.__cname,base)
    materialized[definition]=actual
    for key,value in pairs(definition) do
      if key~='new' and key~='super' then actual[key]=value end
    end
    definition.super=base;definition.new=actual.new
    return actual
  end
  local ok,why=xpcall(function()
    if plan.installCatalog then installed.catalogChanges=plan.installCatalog(undo) end
    for name,value in pairs(protocol) do put(globals.MTTDProto,name,value) end
    for _,binding in ipairs(bindings) do put(byId,binding.id,binding.kind);put(byType,binding.kind,binding.id) end
    for name,value in pairs(env.UIDefines) do
      if name:match('^ID_FORM_DLC') then
        local existing=rawget(globals.UIDefines,name)
        assert(existing==nil or existing==value,'DLC UI ID changed: '..name)
        put(globals.UIDefines,name,value)
      end
    end
    for id,name in pairs(env.UINames or {}) do
      if name:match('^DLC/') then put(globals.UINames,id,name) end
    end
    for name,value in pairs(env.DocDefines) do
      if name:find('DLC',1,true) then put(globals.DocDefines,name,value) end
    end
    for _,name in ipairs(plan.missingEventNames) do
      journal[#journal+1]={target=globals.EventDefine,key=name,value=rawget(globals.EventDefine,name)}
      env.EventDefine[name]=globals.EventDefine:GetEventID(name)
    end
    for _,entry in ipairs(targets) do graft(entry.target,entry.source) end
    local eventBase=globals.require('SLGDLC/EventData/SLGDLCBaseEventData')
    for key,value in pairs(plan.baseHelpers) do
      if type(value)=='function' and type(eventBase[key])~='function'
        and key~='new' and key~='ctor' then put(eventBase,key,value) end
    end
    local shopPath='SLGDLC/EventData/SLGDLCShopEventData'
    if rawget(plan.events[shopPath],'_OnCardAddPush')==nil then
      -- The old override writes a retired pending field and shadows the new base pipeline.
      put(globals.require(shopPath),'_OnCardAddPush',nil)
    end
    local clearContext=eventBase._ClearContext
    if type(clearContext)=='function' then
      put(eventBase,'_ClearContext',function(self,...)
        self:_ClearCardPending()
        return clearContext(self,...)
      end)
    end
    if globals.mtDLCCardData then
      local cards=globals.mtDLCCardData()
      graft(prototype(cards),plan.cardData)
      for _,name in ipairs({'m_SquadsCardPowerSnapshot','m_NewCardMap'}) do
        if cards[name]==nil then put(cards,name,{}) end
      end
      if cards.m_HasNewCardRedPoint==nil then put(cards,'m_HasNewCardRedPoint',false) end
    end
    for key,value in pairs(plan.manager) do
      if type(value)=='function' and key~='new' and key~='ctor' and key~='CreateEventData' and key~='_CanOpenFlagEvent' then
        put(manager,key,value)
      end
    end
    installOptionCosts('SLGDLC/EventData/SLGDLCPlotEventData','DLCStory',
      function(self)local row=self:GetStoryConfig();return row and row.m_StoryID end)
    installOptionCosts('SLGDLC/EventData/SLGDLCChooseEventData','DLC404EventChoose',
      function(self)local row=self:GetChooseConfig();return row and row.m_ID end)
    local oldDefine=globals.require('SLGDLC/SLGDLCEventDefine')
    for _,name in ipairs({'EventType','EventTypeID','DataUpdateSource'}) do
      for key,value in pairs(plan.define[name]) do put(oldDefine[name],key,value) end
    end
    graft(oldDefine,plan.define)
    local secret=materialize(plan.secret).new()
    put(globals,'mtSLGDLCSecretStageEventData',function()return secret end)
    local oldFactory=manager.CreateEventData
    put(manager,'CreateEventData',function(self,context,...)
      if context and context.Config and tonumber(context.Config.m_EventTypeID)==108 then
        context.EventType=23
        return secret
      end
      return oldFactory(self,context,...)
    end)
    local manualGetter=rawget(globals,'mtDLCAdventureManualData')
    if manualGetter then
      local manual=manualGetter()
      graft(prototype(manual),plan.manual)
      for _,name in ipairs({'m_AdventureManualBossProgress','m_AdventureManualLoggedConfigErrors','m_AdventureManualStoryConfigCache'}) do
        if manual[name]==nil then put(manual,name,{}) end
      end
    else
      local manual=materialize(plan.manual).new()
      put(globals,'mtDLCAdventureManualData',function()return manual end)
    end
    for _,definition in pairs(plan.definitions) do
      if definition~=plan.data and definition~=plan.battle and definition~=plan.boss and definition~=plan.manual
        and definition~=plan.cardData then
        materialize(definition)
      end
    end
    local uiClasses,uiStacks
    for i=1,20 do
      local name,value=debug.getupvalue(globals.RegisterLuaUI,i)
      if not name then break end
      if name=='UIFormClass' then uiClasses=value end
      if name=='UIStayInWhichStack' then uiStacks=value end
    end
    assert(type(uiClasses)=='table' and type(uiStacks)=='table','UI registration tables unavailable')
    for name,entry in pairs(plan.ui) do
      local id=entry.definition:GetID()
      local prefab=entry.definition.GetFramePrefabName and entry.definition:GetFramePrefabName()
      if prefab and globals.CS and globals.CS.UIDefinesForLua then
        local registered=globals.CS.UIDefinesForLua.Get(id)
        if registered==nil or tostring(registered)=='' then
          globals.CS.UIDefinesForLua.Register(id,prefab)
          -- The legacy API has no Remove; restore its previous lookup result.
          undo[#undo+1]=function()globals.CS.UIDefinesForLua.Register(id,registered)end
          assert(tostring(globals.CS.UIDefinesForLua.Get(id))==prefab,
            'Native DLC UI prefab registration failed: '..name)
        else assert(tostring(registered)==prefab,'Native DLC UI prefab changed: '..name) end
      end
      local existing=uiClasses[id]
      if existing then graft(existing,entry.definition)
      else
        put(uiClasses,id,materialize(entry.definition));put(uiStacks,id,entry.stack)
      end
    end
    put(stage,'GetBaseStartChallengeInfo',plan.decorateStage(stage.GetBaseStartChallengeInfo,globals))
    if plan.decorateResult then
      local game=prototype(globals.mtGameData())
      put(game,'_OnBattleEnd',plan.decorateResult(game._OnBattleEnd,globals))
    end
    if plan.decorateLoading then
      local loading=globals.require('JobFlow/JobGraphLoadingSLGDLC/Job_LoadingSLGDLC_CloseLoadingUI_Impl')
      put(loading,'OnCloseLoadingUI',plan.decorateLoading(loading.OnCloseLoadingUI,globals))
    end
    if plan.resourceBarSound then
      local resourceBar=globals.require('UI/Widgets/ResourceBar')
      if not resourceBar.SetItemLongPressSoundEnabled then
        put(resourceBar,'SetItemLongPressSoundEnabled',plan.resourceBarSound)
      end
    end
    local socket=globals.GameSocketType.Socket_GameServer
    local sweep=globals.handlerEx(player,'_HandlerMessage_DLC_FastPassSecretStage')
    journal[#journal+1]={target=network.mNetworkEventCallTable,key=30944,value=nil}
    network:AddNetworkEventListener(socket,30944,sweep)
    local event=env.EventDefine.SLGDLC_SecretStageEvent_Started
    local listener=globals.handlerEx(targets[4].target,'OnSecretStageEventStarted')
    globals.EventCenter:AddListener(event,listener)
    undo[#undo+1]=function()globals.EventCenter:RemoveListener(event,listener)end
    local transitionEvent=env.EventDefine.DLC_Enter_Transition
    local transition=function(slgId,sourceId)
      local form=sourceId and globals.GetUIInstanceLua(sourceId)
      if form and form:IsActive() then
        return targets[4].target:PlayDLCEntryTransition(form,slgId,sourceId)
      end
    end
    globals.EventCenter:AddListener(transitionEvent,transition)
    undo[#undo+1]=function()globals.EventCenter:RemoveListener(transitionEvent,transition)end
    local failureEvent=env.EventDefine.DLC_Enter_Failed
    local failure=function(sourceId,tipKey)
      local form=sourceId and globals.GetUIInstanceLua(sourceId)
      if form and form:IsActive() then
        return targets[4].target:ShowDLCEntryFailure(form,sourceId,tipKey)
      end
    end
    globals.EventCenter:AddListener(failureEvent,failure)
    undo[#undo+1]=function()globals.EventCenter:RemoveListener(failureEvent,failure)end
    put(globals,'__WOR_DLC_RUNTIME',installed)
    installed.status='installed';plan.status='installed'
  end,debug.traceback)
  if not ok then installed.rollback();error(why) end
  return installed
end
