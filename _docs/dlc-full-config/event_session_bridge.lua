-- Older native events report teardown through onExit instead of a detach callback.
return function(definition,globals)
  local sourceBind=definition._BindRuntime
  definition._BindRuntime=function(self,node)
    if type(node.RuntimeDetachBinder)=='function' then return sourceBind(self,node) end
    self.m_CSNode=node
    self.m_MapID=tonumber(node:GetSLGDLCID())
    local exit=function()
      if self.m_Runner and not self.m_Runner:IsFinished() then self:_OnRuntimeDetach()
      else self:_OnExit() end
    end
    node:LuaBinder(globals.handlerEx(self,'_OnOpen'),globals.handlerEx(self,'_OnRefresh'),
      exit,globals.handlerEx(self,'_OnPause'))
  end
  definition._OnRuntimeDetach=function(self)
    if self.m_Disposed then return end
    local node=self.m_CSNode
    self.m_CSNode=nil
    if self.m_Runner then self.m_Runner:DetachRuntime() end
    if self.m_Manager then self.m_Manager:DetachRuntimeEventData(node) end
    if node then
      node:LuaBinder(nil,nil,nil,nil)
      if type(node.RuntimeDetachBinder)=='function' then node:RuntimeDetachBinder(nil) end
    end
  end
  definition.Dispose=function(self,closeCS)
    if self.m_Disposed then return end
    self.m_Disposed=true
    local manager=self.m_Manager
    if manager then manager:EndEventChain() end
    if self.m_Runner then self.m_Runner:Dispose();self.m_Runner=nil end
    local node=self.m_CSNode
    self.m_CSNode=nil
    if manager then manager:RemoveEvent(self.m_FlagID,self) end
    if node then
      if closeCS then node:Close() end
      node:LuaBinder(nil,nil,nil,nil)
      if type(node.RuntimeDetachBinder)=='function' then node:RuntimeDetachBinder(nil) end
    end
    if manager and node then manager:DetachRuntimeEventData(node) end
    self.m_Manager=nil;self.m_FlagID=nil;self.m_MapID=nil
  end
  return definition
end
