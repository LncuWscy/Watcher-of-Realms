do
  local state = rawget(_G, "__WOR_TOKEN_SHOP_LOCAL")
  if not state then
    state = {version = 2}
    _G.__WOR_TOKEN_SHOP_LOCAL = state
    local ok, err = pcall(function()
      local shop = mtShopData()
      local class = getmetatable(shop).__index
      local function tokenPrices(product)
        if type(product) ~= "table" or not product.CanBuyWithToken then return nil end
        if type(product.PriceIdAndNum) == "table" and #product.PriceIdAndNum > 0 then
          return nil
        end
        if type(product.vTokenPrice) == "table" and #product.vTokenPrice > 0 then
          return product.vTokenPrice
        end
        local config = product.StoreConfig
        if type(config) ~= "table" or not config.m_voucherprice or
           config.m_voucherprice == "" then return nil end
        local prices = {}
        for _, row in ipairs(mtItemData():AnalysisRewardStr(config.m_voucherprice) or {}) do
          prices[#prices + 1] = {iID = row.ItemId, iNum = row.ItemNum}
        end
        return #prices > 0 and prices or nil
      end
      state.prices = tokenPrices
      local send = class.SendMessage_Shop_Buy
      class.SendMessage_Shop_Buy = function(self, pid, num, cost, show, aid)
        local product = self:GetShopProductData(pid)
        local prices = tokenPrices(product)
        if prices then
          local now = CS.UnityEngine.Time.realtimeSinceStartup
          if state.inFlight and now - state.inFlight.time < 10 then
            _G.__WOR_OFFLINE_SHOP_PENDING = state.inFlight.pending
            return
          end
          cost = tonumber(prices[1].iID) or cost
          state.inFlight = {pid = pid, time = now}
          local pending = rawget(_G, "__WOR_OFFLINE_SHOP_PENDING")
          if type(pending) ~= "table" or pending.pid ~= pid then
            _G.__WOR_OFFLINE_SHOP_PENDING = {
              pid = pid, before = tonumber(product.BuyNum) or 0, num = num or 1
            }
          end
          state.inFlight.pending = _G.__WOR_OFFLINE_SHOP_PENDING
        end
        return send(self, pid, num, cost, show, aid)
      end
      local handler = class.HandlerMessage_Shop_Buy
      class.HandlerMessage_Shop_Buy = function(self, msg, rspcode, ...)
        state.inFlight = nil
        local result = table.pack(handler(self, msg, rspcode, ...))
        if rspcode ~= nil and tonumber(rspcode) ~= 0 then
          _G.__WOR_OFFLINE_SHOP_PENDING = nil
        end
        return table.unpack(result, 1, result.n)
      end
      local tokenBuy = class.TokenBuy
      class.TokenBuy = function(self, product, ...)
        local prices = tokenPrices(product)
        if not prices then return tokenBuy(self, product, ...) end
        local pid = tonumber(product.Id or product.ProductId or product.iProductId)
        if not pid then return tokenBuy(self, product, ...) end
        return self:SendMessage_Shop_Buy(pid, 1, prices[1].iID, true,
          tonumber(product.iActivityId or product.ActivityId))
      end
      state.installed = true
    end)
    if not ok then state.error = tostring(err) end
  end
end
