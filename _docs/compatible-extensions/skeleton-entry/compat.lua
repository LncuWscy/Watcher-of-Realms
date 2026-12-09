return function(env)
  local native=mtFunctionData()
  local proxy=setmetatable({},{__index=native})
  proxy.IsUnlock=function(_,id,...)
    if id==216 then return mtStageData():IsStagePass(1005003) end
    return native:IsUnlock(id,...)
  end
  proxy.CheckConditionWithStr=function(_,text,isOr,defaultValue)
    if text==nil or text=='' then return defaultValue~=false end
    local conditions={}
    for segment in tostring(text):gmatch('[^;]+') do
      local row={}
      for token in segment:gmatch('[^,]+') do row[#row+1]=assert(tonumber(token),'Invalid skeleton prerequisite') end
      assert(#row>=2,'Incomplete skeleton prerequisite')
      conditions[#conditions+1]=row
    end
    return native:_CheckCondition(conditions,isOr,defaultValue)
  end
  env.mtFunctionData=function()return proxy end
  local heroes=mtHeroData()
  local heroProxy=setmetatable({},{__index=heroes})
  heroProxy.ChangeTeamDataLittleSkeleton=function(_,rows)
    local team={}
    for _,row in ipairs(rows or {}) do
      assert(row.uiId and row.uiSquadId and row.uiLordPosition,'Invalid skeleton team member')
      team[#team+1]={iHeroId=row.uiId,iSquadId=row.uiSquadId,iLordPosition=row.uiLordPosition}
    end
    heroes.m_TeamData=heroes.m_TeamData or {}
    heroes.m_TeamData[5003000]=team
  end
  env.mtHeroData=function()return heroProxy end
  env.CS_BigMapLuaExchanger=function()
    local exchanger=CS_BigMapLuaExchanger()
    local result={}
    result.IsInBigMap=function()
      local manager=CS_BigMapManager()
      if manager.LaunchContainer==nil then return false end
      local cfg=manager:GetLaunchContainerConfig()
      return cfg and not cfg:GetError() and
        CS.UnityEngine.SceneManagement.SceneManager.GetActiveScene().name==cfg.m_SceneName
    end
    return setmetatable(result,{__index=function(_,key)
      local value=exchanger[key]
      if type(value)=='function' then return function(_,...)return value(exchanger,...)end end
      return value
    end})
  end
  env.MTTD=setmetatable({Function_LittleSkeleton=216},{__index=MTTD})
  env.PlayerRecordDefine=setmetatable({
    LittleSkeleton_ContainerIDSaved='LittleSkeleton_ContainerIDSaved',
    LittleSkeletonReceiveDailyRes='LittleSkeletonReceiveDailyRes',
    LittleSkeleton_StaminaSaveTime='LittleSkeleton_StaminaSaveTime',
    LittleSkeleton_StaminaRedPointOpenTime='LittleSkeleton_StaminaRedPointOpenTime'},
    {__index=PlayerRecordDefine})
  env.BigMapCopyType=setmetatable({BigMapLittleSkeleton=11,BigMapLittleSkeletonBranches=12},
    {__index=BigMapCopyType})
end
