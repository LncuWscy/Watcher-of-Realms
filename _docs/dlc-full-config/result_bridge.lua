-- Route only reserved DLC battles through their paired native result prefab.
return function(previous,globals)
  assert(type(previous)=='function','Missing legacy battle result router')
  local environment=setmetatable({}, {__index=globals})
  environment.ShowUI=function(id,fight,stage,...)
    if id==globals.UIDefines.ID_FORM_BATTLEEND then
      local context=globals.mtStageData():GetBattleData()
      if context and tonumber(context.m_StageId)==tonumber(stage)
        and (tonumber(context.m_DLCBattleMapId) or 0)>0
        and (tonumber(context.m_DLCBattleEventId) or 0)>0 then
        id=assert(globals.UIDefines.ID_FORM_DLCBATTLEEND,'DLC result UI is not installed')
      end
    end
    return globals.ShowUI(id,fight,stage,...)
  end
  local copy=assert(load(string.dump(previous),'DLCResultRouterCompat','b',environment))
  for i=1,100 do
    local name=debug.getupvalue(previous,i)
    if not name then break end
    if name=='_ENV' then debug.setupvalue(copy,i,environment)
    else debug.upvaluejoin(copy,i,previous,i) end
  end
  return copy
end
