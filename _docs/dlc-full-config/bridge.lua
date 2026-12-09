-- Prepare the DLC method updates without constructing or resetting live singletons.
return function(options)
  local globals=options.globals or _G
  local read=assert(options.read)
  local data=assert(load(read('config.lua'),'DLCFullConfiguration','t',{}))()
  assert(data.revision==1,'Unexpected DLC client configuration')
  local environment=setmetatable({},{__index=globals})
  local allowed=assert(load(read('module_index.lua'),'DLCModuleIndex','t',{}))()
  local modules,facades,definitions={},{},{}
  local missing=setmetatable({GetError=function()return true end},{__index=function()return nil end})
  local function key(row,keys,count)
    local parts={}
    for i=1,count or #keys do parts[i]=tostring(row[keys[i]]) end
    return table.concat(parts,':')
  end
  local function makeFacade(name,tableData)
    local native=globals['CData_'..name]
    local keys=tableData.keys
    local result,all,groups={},{},{}
    local function nativeRow(row)
      if not native then return nil end
      local suffix={}
      local values={}
      for i,field in ipairs(keys) do suffix[i]=field:gsub('^m_','');values[i]=row[field] end
      local getter=native['GetValue_By'..table.concat(suffix,'And')]
      if not getter then return nil end
      local ok,value=pcall(getter,native,table.unpack(values))
      if ok and value and not value:GetError() then return value end
    end
    for _,row in ipairs(tableData.rows) do
      local fallback=nativeRow(row)
      local values={}
      for field,value in pairs(row) do values[field]=value end
      for _,field in ipairs(tableData.localized_fields or {}) do
        if row[field]==nil or row[field]=='' then
          local parts={}
          for i,key in ipairs(keys) do parts[i]=tostring(row[key]) end
          local language=globals.CS and globals.CS.LanguageMgr
          if language then
            local localized=language.GetLanguageValue(0,name..'_'..field:sub(3)..'_'..table.concat(parts,'_'))
            -- 本端客户端语言表没有 DLC 行：缺文本时退回原生/原始值，不中止整包装载
            if localized~=nil and tostring(localized)~='******' then
              values[field]=tostring(localized)
            elseif fallback and fallback[field]~=nil then values[field]=fallback[field]
            else values[field]=row[field] or '' end
          elseif fallback then values[field]=fallback[field]
          else values[field]=row[field] end
        end
      end
      if name=='DLC106FinalBossDifficulty' then
        values.m_UnlockStageID=0;values.m_GoToFLagID=0
      end
      values.GetError=function()return false end
      local wrapped=setmetatable(values,{__index=function(_,field)
        if fallback then return fallback[field] end
        return nil
      end})
      local id=key(row,keys)
      assert(not all[id],'Duplicate DLC configuration key '..name..':'..id)
      all[id]=wrapped
      if #keys==2 then
        local first=row[keys[1]]
        groups[first]=groups[first] or {}
        groups[first][row[keys[2]]]=wrapped
      end
    end
    local suffix={}
    for i,field in ipairs(keys) do suffix[i]=field:gsub('^m_','') end
    result['GetValue_By'..table.concat(suffix,'And')]=function(_, ...)
      local values={...}
      for i=1,#keys do values[i]=tostring(values[i]) end
      return all[table.concat(values,':')] or missing
    end
    if #keys==2 then
      result['GetValue_By'..suffix[1]]=function(_,value)return groups[value] or {} end
    end
    result.GetAll=function()
      if #keys==2 then return groups end
      local rows={}
      for _,row in pairs(all) do rows[row[keys[1]]]=row end
      return rows
    end
    result.HasData=function(self,...)
      return not self['GetValue_By'..table.concat(suffix,'And')](self,...):GetError()
    end
    return result
  end
  for name,tableData in pairs(data.tables) do
    facades[name]=makeFacade(name,tableData)
    environment['CData_'..name]=facades[name]
  end
  -- Definitions only: .new() at module scope must not run constructors or add listeners.
  environment.class=function(name,base)
    local definition={__cname=name,super=base}
    setmetatable(definition,{__index=base})
    definition.new=function()return definition end
    definitions[name]=definition
    return definition
  end
  environment.LoadPartialClass=function(target,partial)
    local parts=rawget(target,'__partial_classes') or {}
    target.__partial_classes=parts;parts[#parts+1]=partial
    for name,value in pairs(partial) do
      if type(value)=='function' and name:sub(1,2)~='__' and name~='ctor' and name~='new' then
        assert(rawget(target,name)==nil,'Duplicate DLC partial method: '..name)
        target[name]=value
      end
    end
  end
  local source
  environment.require=function(name)
    if name=='SLGDLC/EventData/SLGDLCBaseEventData' then return globals.require(name) end
    if modules[name] then return modules[name] end
    if name:sub(1,15)=='DocAgent/CData_' then
      local facade=facades[name:sub(16)]
      if facade then return facade end
    end
    if allowed[name] then return source(name) end
    return globals.require(name)
  end
  source=function(name)
    if modules[name] then return modules[name] end
    local value=assert(load(read('modules/'..name..'.luac'),'@DLCBridge/'..name,'b',environment))()
    value=value or environment[name:match('([^/]+)$')]
    assert(type(value)=='table','DLC module did not return a definition: '..name)
    modules[name]=value
    return value
  end
  local define=source('SLGDLC/SLGDLCEventDefine')
  local dlc=source('GameData/DLCData/DLCData')
  local battle=source('SLGDLC/EventData/SLGDLCBattleEventData')
  local boss=source('SLGDLC/EventData/SLGDLCFinalBossEventData')
  local secret=source('SLGDLC/EventData/SLGDLCSecretStageEventData')
  local sourceFocus=battle._TryFocusLastInteractFlag
  battle._TryFocusLastInteractFlag=function(self,manager)
    if type(manager.MoveCameraToLastInteractFlag)=='function' then return sourceFocus(self,manager) end
    local proxy=setmetatable({MoveCameraToLastInteractFlag=function(_,id)return manager:MoveCameraToFlag(id)end},
      {__index=function(_,key)
        local value=manager[key]
        if type(value)=='function' then return function(_,...)return value(manager,...)end end
        return value
      end})
    return sourceFocus(self,proxy)
  end
  -- A nonconsecutive sweep must not hide an earlier, still-unclaimed challenge layer.
  local originalCurrent=battle.GetCurrentLayerNum
  battle.GetCurrentLayerNum=function(self,...)
    if self:GetEventTypeID()~=103 then return originalCurrent(self,...) end
    local claimed=self:GetClaimedStageIDs()
    local layers=self:GetLayerConfigList()
    for _,row in ipairs(layers) do if not claimed[row.m_StageID] then return row.m_LayerNum end end
    return #layers+1
  end
  local sourceStates=battle.GetPhase4LayerStates
  battle.GetPhase4LayerStates=function(self,...)
    local states=sourceStates(self,...)
    local nextChallenge=true
    for _,state in ipairs(states) do
      state.canChallenge=nextChallenge and not state.isClaimed
      state.isNextChallenge=state.canChallenge
      if not state.isClaimed then nextChallenge=false end
    end
    return states
  end
  local plan={revision=1,configuration=data,modules=modules,facades=facades,environment=environment,
    definitions=definitions,data=dlc,battle=battle,boss=boss,secret=secret,define=define,status='prepared_not_installed'}
  plan.prepareEvents=function()
    if plan.events then return plan.events end
    local events={}
    plan.manager=source('SLGDLC/SLGDLCEventManager')
    local adaptSession=assert(load(read('event_session_bridge.lua'),'DLCEventSessionBridge','t',globals))()
    plan.session=adaptSession(source('SLGDLC/SLGDLCEventSession'),globals)
    for name in pairs(allowed) do
      if name:match('^SLGDLC/EventData/') and
        name~='SLGDLC/EventData/SLGDLCBattleEventData' and
        name~='SLGDLC/EventData/SLGDLCBaseEventData' and
        name~='SLGDLC/EventData/SLGDLCFinalBossEventData' and
        name~='SLGDLC/EventData/SLGDLCSecretStageEventData' then
        events[name]=source(name)
      end
    end
    plan.baseHelpers=source('SLGDLC/EventData/SLGDLCBaseEventData')
    plan.events=events
    return events
  end
  plan.prepareUI=function()
    if plan.ui then return plan.ui end
    local registrations={}
    environment.RegisterLuaUI=function(name,definition,stack,fullscreen)
      assert(not registrations[name],'Duplicate DLC UI registration')
      registrations[name]={definition=definition,stack=stack,fullscreen=fullscreen}
    end
    source('UI/UIDefines');source('Doc/DocDefines')
    if globals.UIHelper then
      local rewards=assert(load(read('rewards_bridge.lua'),'DLCRewardsBridge','t',globals))()(globals)
      environment.UIHelper=setmetatable({NewRewardsByInfinityGridWithOutPool=rewards},
        {__index=globals.UIHelper})
    end
    -- Keep existing numeric event IDs; re-running EventDefine would renumber them.
    local events={}
    for name,value in pairs(globals.EventDefine) do events[name]=value end
    local names=assert(load(read('event_names.lua'),'DLCEventNames','t',{}))()
    plan.missingEventNames={}
    for i,name in ipairs(names) do
      if rawget(events,name)==nil then
        events[name]=-2000000000+i
        plan.missingEventNames[#plan.missingEventNames+1]=name
      end
    end
    environment.EventDefine=events
    plan.uiUtil=source('UI/DLC/SLGDLCEventUIUtil')
    plan.manual=source('GameData/DLCData/DLCAdventureManualData')
    plan.cardData=source('GameData/DLCData/DLCCardData')
    local names={'Form_DLCHideLevelEvent','Form_DLCHideLevelAutoSweep','Form_DLCBossEvent',
      'Form_DLCBossEventSweep','Form_DLCBossChallenge','Form_DLCEntry','Form_DLCAdventureManual',
      'Wiget_DLCAdventureManualHeroPlot','Wiget_DLCAdventureManualBossPlot','Wiget_DLCAdventureManualPlotOverview',
      'Form_DLCBattleEnd','Form_DLCExchangeCard','Form_DLCCardLevelUpEvent','Form_DLCCardLevelUpSuccess',
      'Form_DLCDicePopUp'}
    for _,name in ipairs(names) do source('UI/DLC/'..name) end
    source('UI/DLCShop/Form_DLCShop');source('UI/DLCShop/Form_DLCShopBuyPopUp')
    plan.ui=registrations
    return registrations
  end
  return plan
end
