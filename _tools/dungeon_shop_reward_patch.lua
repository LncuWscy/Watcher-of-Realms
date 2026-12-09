-- ShopBuy_SC has no reward vector. Bind receipts to newly cached gear UIDs
-- after the server's authoritative prepush, never to the hidden box icon.
do
  if not rawget(_G, '__WOR_DUNGEON_SHOP_RECEIPT') then
    local state = {}
    local class = getmetatable(mtEquipSecretShopData()).__index
    class.SendMessage_EquipSecret_BuyProductAsync = function(self, grid, num)
      local now = CS.UnityEngine.Time.realtimeSinceStartup
      if state.pending and now - state.pending < 10 then return end
      local product
      for _, row in ipairs(self:GetShopData() or {}) do
        if row.GridId == grid then product = row; break end
      end
      if not product then return end
      local before = {}
      for uid in pairs(mtEquipData():GetAllEquips() or {}) do before[uid] = true end
      local oldCount = mtItemData():GetItemNumById(product.ItemId)
      local msg = MTTDProto.Cmd_Equip_ShopBuy_CS()
      msg.iGridId, msg.iNum = grid, num
      state.pending = now
      mtNetworkManager():SendGameMessageAsync(msg, function(reply)
        state.pending = nil
        for _, row in ipairs(self:GetShopData() or {}) do
          if row.GridId == grid then row.BuyNum = row.BuyNum + num; break end
        end
        EventCenter:Broadcast(EventDefine.EquipSecretShop_Refresh)
        local rewards = {}
        local isBox = product.ItemId == 35231 or product.ItemId == 35232
        local expected = num * product.ItemNum
        if isBox or product.EquipData then
          for uid, equip in pairs(mtEquipData():GetAllEquips() or {}) do
            if not before[uid] and (isBox or equip.iItemId == product.ItemId) then
              rewards[#rewards + 1] = {iID = equip.iItemId, iNum = 1, iParam = uid}
            end
          end
          if #rewards ~= expected then
            state.error = 'Equipment receipt does not match authoritative inventory'
            return
          end
        elseif mtItemData():GetItemNumById(product.ItemId) >= oldCount + expected then
          rewards[1] = {iID = product.ItemId, iNum = expected}
        end
        state.lastRewards = rewards
        if #rewards > 0 then ShowUI(UIDefines.ID_FORM_ITEMREWARD, rewards, nil, false) end
      end)
    end
    _G.__WOR_DUNGEON_SHOP_RECEIPT = state
  end
end
