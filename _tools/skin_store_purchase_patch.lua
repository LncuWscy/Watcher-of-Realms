do
  local state = rawget(_G, "__WOR_SKIN_STORE_PURCHASE")
  if not state then
    state = {version = 1}
    _G.__WOR_SKIN_STORE_PURCHASE = state
  end

  if not state.expiryGateInstalled then
    local ok, err = pcall(function()
      local activity = mtActivityData()
      local activityMeta = type(activity) == "table" and getmetatable(activity) or nil
      local activityClass = type(activityMeta) == "table" and activityMeta.__index or nil
      local activityOwner = type(activityClass) == "table" and activityClass or activity
      local checkSkinShop = assert(activityOwner.CheckSkinShopHasProduct)

      activityOwner.CheckSkinShopHasProduct = function(self, pid, ...)
        local shop = mtShopData()
        local product = shop:GetShopProductData(tonumber(pid) or 0)
        if type(product) == "table" and
           tonumber(product.ShopTypeId) == 170 and
           tonumber(product.ShopShelfId) == 1701 then
          return true
        end
        return checkSkinShop(self, pid, ...)
      end
      state.expiryGateInstalled = true
    end)
    if not ok then state.expiryGateError = tostring(err) end
  end

  if not state.installed then
    local ok, err = pcall(function()
      local service = require("UI/Services/Shop/Service_Shop_Product")
      local direct = assert(service.DirectBuy)

      local function findNativeSend(shop)
        local mt = type(shop) == "table" and getmetatable(shop) or nil
        local class = type(mt) == "table" and mt.__index or nil
        local send = type(class) == "table" and class.SendMessage_Shop_Buy or nil
        for _ = 1, 8 do
          if type(send) ~= "function" then return nil end
          local inner
          for index = 1, 16 do
            local name, value = debug.getupvalue(send, index)
            if not name then break end
            if name == "send" and type(value) == "function" then
              inner = value
              break
            end
          end
          if not inner then return send end
          send = inner
        end
        return send
      end

      service.DirectBuy = function(product, buyNum, currencyJumpCb, ...)
        local pid = type(product) == "table" and
                    tonumber(product.Id or product.ProductId or product.iProductId) or 0
        local shop = mtShopData()
        local live = pid > 0 and shop:GetShopProductData(pid) or nil
        if type(live) ~= "table" or
           tonumber(live.ShopTypeId or product.ShopTypeId) ~= 170 or
           tonumber(live.ShopShelfId or product.ShopShelfId) ~= 1701 then
          return direct(product, buyNum, currencyJumpCb, ...)
        end

        local tokenState = rawget(_G, "__WOR_TOKEN_SHOP_LOCAL")
        local prices
        if type(tokenState) == "table" and type(tokenState.prices) == "function" then
          local ok, result = pcall(tokenState.prices, live)
          if ok then prices = result end
        end
        if type(prices) ~= "table" or #prices == 0 then
          prices = live.vTokenPrice or live.PriceIdAndNum
        end
        local price = type(prices) == "table" and prices[1] or nil
        local currency = type(price) == "table" and
                         tonumber(price.iID or price.Id or price.ItemId) or 0
        local count = math.max(1, math.floor(tonumber(buyNum) or 1))
        local nativeSend = findNativeSend(shop)
        if currency <= 0 or type(nativeSend) ~= "function" then
          state.error = "skin shop purchase route unavailable"
          return false
        end

        local oldRawActivityId = rawget(live, "iActivityId")
        local oldRawActivityIdAlias = rawget(live, "ActivityId")
        local pending = {pid = pid, before = tonumber(live.BuyNum) or 0, num = count}
        _G.__WOR_OFFLINE_SHOP_PENDING = pending
        local tokenState = rawget(_G, "__WOR_TOKEN_SHOP_LOCAL")
        if type(tokenState) == "table" then
          tokenState.inFlight = {
            pid = pid, time = CS.UnityEngine.Time.realtimeSinceStartup,
            pending = pending,
          }
        end

        rawset(live, "iActivityId", 0)
        rawset(live, "ActivityId", 0)
        local result = table.pack(pcall(nativeSend, shop, pid, count, currency, true, 0))
        if oldRawActivityId == nil then rawset(live, "iActivityId", nil)
        else rawset(live, "iActivityId", oldRawActivityId) end
        if oldRawActivityIdAlias == nil then rawset(live, "ActivityId", nil)
        else rawset(live, "ActivityId", oldRawActivityIdAlias) end
        if not result[1] then
          _G.__WOR_OFFLINE_SHOP_PENDING = nil
          if type(tokenState) == "table" then tokenState.inFlight = nil end
          error(result[2])
        end
        state.last = {pid = pid, currency = currency, count = count, activityId = 0}
        return true
      end

      state.installed = true
    end)
    if not ok then state.error = tostring(err) end
  end
end
