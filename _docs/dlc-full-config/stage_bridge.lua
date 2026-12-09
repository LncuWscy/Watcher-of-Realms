-- The legacy squad UI does not forward the new final-boss level selection.
return function(previous,environment)
  return function(self,...)
    local result=table.pack(previous(self,...))
    local request=result[1]
    if not request or (request.uiDLCMapId or 0)<=0 or (request.uiDLCEventId or 0)<=0 then
      return table.unpack(result,1,result.n)
    end
    local boss=environment.mtSLGDLCFinalBossEventData()
    if not boss or boss.m_BattleMapId~=request.uiDLCMapId or boss:GetBattleStageID()~=request.iStageId then
      return table.unpack(result,1,result.n)
    end
    local event=environment.mtDLCData():GetEvent(request.uiDLCMapId,request.uiDLCEventId)
    local row=event and environment.CData_DLCEvent:GetValue_ByEventID(event.uiEventCfgId)
    if not row or row:GetError() or row.m_EventTypeID~=106 or
      tonumber(row.m_EventParameter)~=boss:GetBossId() then
      return table.unpack(result,1,result.n)
    end
    local fixed=boss:GetFixedLevelEntryId()
    local level=boss:GetBattleStartBossLevel()
    assert(fixed>0 and level>=1 and level<=boss:GetBossLevelLimit() and level==math.floor(level),
      'Invalid reserved DLC final-boss level')
    local entries=boss:GetBattleStartDifficultyIdsSnapshot()
    local selected,seen={},{}
    selected[1]=fixed;seen[fixed]=true
    for _,id in ipairs(entries) do
      if not seen[id] then selected[#selected+1]=id;seen[id]=true end
    end
    request.vDifficultyEntryId=selected
    request.mDifficultyEntryIdNum={[fixed]=level}
    return table.unpack(result,1,result.n)
  end
end
