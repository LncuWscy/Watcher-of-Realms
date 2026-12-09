-- Scoped reward lists for incoming DLC windows; legacy global widgets stay unchanged.
return function(globals)
  local commonItem=globals.require('UI/Widgets/CommonItemNew')
  return function(list,playDefaultSound)
    if not list then return nil end
    local tab={m_Items={}}
    local function prepareItem(item,go)
      if not item.__dlcRevertScale then
        local previous=assert(item._RevertParentScale,'Missing legacy item scale helper')
        item.__dlcRevertScale=previous
        item._RevertParentScale=function(self,trans)
          local scale=self.m_LayoutScale
          if not scale then return previous(self,trans) end
          assert(scale.x>0 and scale.y>0,'Invalid DLC item layout scale')
          if 1/scale.x>1 then trans:SetLocalScale(1/scale.x,1/scale.y,1)
          else trans:SetLocalScale(1,1,1) end
        end
      end
      local scale=tab.m_LayoutScale
      if scale then
        local trans,root=go.transform,list.transform
        local seen={}
        while trans~=root do
          assert(trans and not seen[trans],'DLC reward is outside its grid')
          seen[trans]=true
          scale=globals.CS.UnityEngine.Vector3.Scale(scale,trans.localScale)
          trans=trans.parent
        end
      end
      item.m_LayoutScale=scale
    end
    list:RegisterBindCallback(function(cache,go,index)
      local id=go:GetInstanceID()
      local reward=tab.RewardList[index+1]
      if tab.m_FinalBindFunc then
        tab.m_FinalBindFunc(cache,go,index,id)
      else
        local item=tab.m_Items[id]
        local isNew=item==nil
        if isNew then item=commonItem.new();tab.m_Items[id]=item end
        prepareItem(item,go)
        if isNew then item:InitWithGo(go,reward) else item:SetData(reward) end
        item:SetCustomSoundSwitch(playDefaultSound~=false)
        item:ShowGot(tab.IsGet)
      end
      if tab.m_BindFunc then tab.m_BindFunc(tab.m_Items[id],reward) end
    end)
    function tab:SetBindFunc(fn)self.m_BindFunc=fn end
    function tab:SetFinalBindFunc(fn)self.m_FinalBindFunc=fn end
    function tab:SetLayoutScale(scale)self.m_LayoutScale=scale end
    function tab:Refresh(rewards,isGet)
      self.RewardList=rewards;self.IsGet=isGet or false
      list:ForceUpdate(rewards and #rewards or 0,true)
    end
    function tab:OnInactive()
      self.m_Items={}
      list:Clear()
    end
    return tab
  end
end
