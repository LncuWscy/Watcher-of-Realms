-- The stock reward form converts equipment rewards to plain item IDs and
-- drops iParam (the persistent equipment UID). CommonItemNew already supports
-- EquipUid, EquipData and ItemQuality, so preserve those fields instead of
-- replacing the official reward page or inventing a separate UI.
if not rawget(_G, "__WOR_BLACK_MARKET_EQUIP_REWARD_PATCHED") then
  local ok, patchError = pcall(function()
    local form = require("UI/Form_ItemReward")
    if type(form) ~= "table" or type(form._InitItemList) ~= "function" then
      error("Form_ItemReward._InitItemList unavailable")
    end
    local commonItem = require("UI/Widgets/CommonItemNew")
    if type(commonItem) ~= "table" or type(commonItem.SetData) ~= "function"
        or type(commonItem.ShowSellStatus) ~= "function" then
      error("CommonItemNew reward hooks unavailable")
    end

    local originalInitItemList = form._InitItemList
    local originalSetData = commonItem.SetData
    local originalShowSellStatus = commonItem.ShowSellStatus

    local function isEquipment(itemId)
      local config = CData_Item:GetValue_ByItemId(tonumber(itemId) or 0)
      return config and not config:GetError()
        and config.m_ItemType == ItemType.Equip
    end

    local function findMarketPreview(itemId)
      local data = mtBlackMarketData and mtBlackMarketData() or nil
      local goods = type(data) == "table" and data.m_BlackMarketGoods or nil
      if type(goods) ~= "table" then return nil end
      for _, good in ipairs(goods) do
        if type(good) == "table" and tonumber(good.GoodId) == itemId
            and good.EquipInfo then
          return good.EquipInfo
        end
      end
      return nil
    end

    local function findEquipment(uid, itemId)
      local data = mtEquipData and mtEquipData() or nil
      if type(data) == "table" and type(data.GetEquipByUid) == "function"
          and uid > 0 then
        local equipment = data:GetEquipByUid(uid)
        if equipment then return equipment end
      end
      return findMarketPreview(itemId)
    end

    local function augmentEquipmentRows(itemList, rewardList)
      if type(itemList) ~= "table" or type(rewardList) ~= "table" then return end
      local used = {}
      for _, reward in ipairs(rewardList) do
        local itemId = tonumber(reward.iID or reward.ItemId) or 0
        local uid = tonumber(reward.iParam or reward.EquipUid) or 0
        if itemId > 0 and uid > 0 and isEquipment(itemId) then
          local row = nil
          for _, candidate in ipairs(itemList) do
            local candidateId = tonumber(candidate.iID or candidate.ItemId) or 0
            if not used[candidate] and candidateId == itemId then
              row = candidate
              used[candidate] = true
              break
            end
          end
          if row then
            local equipment = findEquipment(uid, itemId)
            -- CommonItemNew treats legacy iID/iNum equipment rows as
            -- {itemId, equipUid}. Supplying the modern names makes it keep
            -- the real quantity and the separate persistent equipment UID.
            row.ItemId = itemId
            row.ItemNum = tonumber(reward.iNum or reward.ItemNum)
              or tonumber(row.iNum or row.ItemNum) or 1
            row.EquipUid = uid
            row.EquipData = equipment
            row.ItemQuality = tonumber(equipment and equipment.iQuality)
              or tonumber(equipment and equipment.iStarLvl) or 5
            row.__WORBlackMarketEquipReward = true
          end
        end
      end
    end

    form._InitItemList = function(self, rewardList)
      local itemList = originalInitItemList(self, rewardList)
      augmentEquipmentRows(itemList, rewardList)
      return itemList
    end

    commonItem.SetData = function(self, data)
      self.__WORBlackMarketEquipReward =
        type(data) == "table" and data.__WORBlackMarketEquipReward == true
      local results = table.pack(originalSetData(self, data))
      if self.__WORBlackMarketEquipReward then
        originalShowSellStatus(self, false)
        local current = type(self.m_Data) == "table" and self.m_Data or data
        _G.__WOR_BLACK_MARKET_EQUIP_REWARD_LAST_UID =
          type(current) == "table" and tonumber(current.EquipUid) or nil
        _G.__WOR_BLACK_MARKET_EQUIP_REWARD_LAST_SELL_PARAM =
          self.m_ShowSellStatusParam
        _G.__WOR_BLACK_MARKET_EQUIP_REWARD_CLEAR_HITS =
          (tonumber(_G.__WOR_BLACK_MARKET_EQUIP_REWARD_CLEAR_HITS) or 0)
          + 1
      end
      return table.unpack(results, 1, results.n)
    end

    commonItem.ShowSellStatus = function(self, active, ...)
      if self.__WORBlackMarketEquipReward then active = false end
      return originalShowSellStatus(self, active, ...)
    end

    _G.__WOR_BLACK_MARKET_EQUIP_REWARD_FORM = form
    _G.__WOR_BLACK_MARKET_EQUIP_REWARD_ORIG_INIT = originalInitItemList
    _G.__WOR_BLACK_MARKET_EQUIP_REWARD_COMMON_ITEM = commonItem
    _G.__WOR_BLACK_MARKET_EQUIP_REWARD_ORIG_SET_DATA = originalSetData
    _G.__WOR_BLACK_MARKET_EQUIP_REWARD_ORIG_SHOW_SELL = originalShowSellStatus
    _G.__WOR_BLACK_MARKET_EQUIP_REWARD_CLEAR_HITS = 0
    _G.__WOR_BLACK_MARKET_EQUIP_REWARD_LAST_UID = nil
    _G.__WOR_BLACK_MARKET_EQUIP_REWARD_LAST_SELL_PARAM = nil
    _G.__WOR_BLACK_MARKET_EQUIP_REWARD_PATCHED = true
  end)
  if not ok then
    _G.__WOR_BLACK_MARKET_EQUIP_REWARD_PATCH_ERROR =
      tostring(patchError):sub(1, 500)
  end
end

