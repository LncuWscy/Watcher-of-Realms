return function(runtime,read)
  local state=runtime.entry
  local guide={running=false,phase='waiting',version=1}
  local private=tostring(CS.UnityEngine.Application.dataPath):find('cxswz_dlc_validation',1,true)
  local recordKey='OfflineLittleSkeletonEntryGuideV2'..(private and '_Validation' or '')
  local source=assert(load(read('guides.lua'),'SkeletonOfficialGuides','t',{}))().Singleton_LittleSkeleton_123
  local function copy(value)
    if type(value)~='table' then return value end
    local result={};for key,item in pairs(value)do result[key]=copy(item)end;return result
  end
  local function scoped(fn,env)
    local result=assert(load(string.dump(fn),'SkeletonEntryGuideMethod','b',env))
    for i=1,30 do
      local name=debug.getupvalue(fn,i)
      if not name then break end
      if name=='_ENV' then debug.setupvalue(result,i,env)
      else debug.upvaluejoin(result,i,fn,i) end
    end
    return result
  end
  local function scopeNode(node,env)
    local keys,seen={},{}
    local function collect(layer)
      if type(layer)~='table' or seen[layer] then return end
      seen[layer]=true
      for key,value in pairs(layer)do
        if type(key)=='string' and type(value)=='function' and key:sub(1,2)~='__' then keys[key]=true end
      end
      collect(rawget(layer,'super'));collect(rawget(layer,'class'))
      local meta=getmetatable(layer)
      if type(meta)=='table' then collect(rawget(meta,'__index')) end
    end
    collect(node)
    for key in pairs(keys)do
      local fn=node[key]
      if type(fn)=='function' and debug.getinfo(fn,'S').what=='Lua' then node[key]=scoped(fn,env)end
    end
  end
  local function stop(reason,completed)
    if not guide.running then return end
    guide.running=false;guide.phase=completed and 'complete' or 'cancelled'
    if guide.script then guide.script:Shutdown();guide.script=nil end
    if guide.proxy then
      guide.proxy.m_maskNames={}
      guide.proxy:CloseGlobalMask('SkeletonEntryCleanup')
      guide.proxy=nil
    end
    if completed then
      state.guideComplete=true
      mtPlayerRecord():SetIntPrefs(recordKey,1);mtPlayerRecord():Save()
    else guide.error=reason end
  end
  guide.cancel=function(reason)stop(reason or 'Guide cancelled',false)end
  guide.complete=function()stop(nil,true)end
  local function start(mainOnly)
    if guide.running or mtGameGuide():IsRunningGuide() then return false end
    guide.attempted=true;guide.error=nil
    local data=copy(source)
    data.name='OfflineLittleSkeletonEntry_1';data.scriptId=900216
    local byIndex={}
    for _,node in pairs(data.nodes)do byIndex[node.index]=node end
    -- Keep the source intro sequence, but target the restored main-screen icon.
    byIndex[9].m_Path=assert(state.guidePath,'Skeleton entry path is unavailable')
    local camera=byIndex[11];camera.nodeTypeId=115;camera.m_time=0.2
    camera.m_isScaleTime=false;camera.m_bPause=false;camera.m_useMask=false;camera.m_showMask=false
    if mainOnly then byIndex[10].triggerOuts={[0]={{nodeId=1,triggerIndex=0}}} end
    local env=setmetatable({},{__index=_G})
    local oldRequire=require
    env.require=function(name)
      if name=='Guide/gen/OfflineLittleSkeletonEntry_1' then return data end
      return oldRequire(name)
    end
    local globalGuide=mtGameGuide()
    local guideProxy=setmetatable({m_maskNames={}},{__index=globalGuide})
    guideProxy.CloseCurGuide=function()guide.cancel('Guide target was not found')end
    guideProxy.Checkpoint=function()end
    guide.proxy=guideProxy
    env.mtGameGuide=function()return guideProxy end
    local class=oldRequire('GuideRuntime/StateScript')
    local script=class.new();script.m_ScriptName=data.name
    script.LoadScript=scoped(script.LoadScript,env);script:LoadScript()
    for _,node in pairs(script.m_nodes)do
      local cfg=node:GetSD()
      scopeNode(node,env)
      if cfg.nodeTypeId==127 then
        node.OnTriggerInIn=function(self)self:SendTriggerOut(StateScriptDefines.SS_OUT_NODESAVE_OUT)end
        node.OnTriggerInFinish=node.OnTriggerInIn
      end
    end
    script:Init();guide.script=script;guide.running=true
    guide.phase=mainOnly and 'main' or 'intro'
    -- Zero is a source save checkpoint; a negative index starts the entry node.
    script:Run(-1)
    start_LuaCoroutine(function()
      local started=CS.UnityEngine.Time.realtimeSinceStartup
      while guide.running do
        local ok,why=pcall(script.Update,script,CS.UnityEngine.Time.deltaTime)
        if not ok then guide.cancel(tostring(why));break end
        if CS.UnityEngine.Time.realtimeSinceStartup-started>300 then
          guide.cancel('Entry guide timed out');break
        end
        coroutine.yield_WaitForFrame(1)
      end
    end)
    return true
  end
  guide.start=start
  guide.onOpen=function()
    if guide.running then guide.phase='main'
    elseif not state.guideComplete then start(true) end
  end
  guide.update=function(form)
    if guide.running or guide.attempted or state.guideComplete then return end
    if not mtStageData():IsStagePass(1005003) or mtGameGuide():IsRunningGuide() then return end
    if mtPlayerRecord():GetIntPrefs(recordKey,0)==1 then state.guideComplete=true;return end
    guide.attempted=true;start(false)
  end
  return guide
end
