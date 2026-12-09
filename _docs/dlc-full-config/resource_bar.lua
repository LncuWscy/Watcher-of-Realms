-- Backport the new sound switch using the existing long-press widget API.
return function(globals)
  globals=globals or _G
  return function(self,itemId,enabled)
    if not self:_CheckItemIdValid(itemId) then return end
    local item=self.m_BarItems[itemId].m_Item
    local callback=enabled and globals.handlerSFXEx(item,'_OnItemLongPress','ResourceBarItem_m_Button_energy')
      or globals.handlerEx(item,'_OnItemLongPress')
    item.m_LongPress:AddLongPressClick(callback)
  end
end
