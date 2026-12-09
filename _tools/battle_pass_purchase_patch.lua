do
  local previous = rawget(_G, '__WOR_PASS_PURCHASE_UI')
  if previous and previous.version ~= 2 then
    local function unwrap(fn, upvalue)
      if type(fn) ~= 'function' then return fn end
      local info = debug.getinfo(fn, 'S')
      if not info or not tostring(info.source):find('battle_pass_purchase_patch.lua', 1, true) then return fn end
      for i = 1, 20 do
        local name, value = debug.getupvalue(fn, i)
        if not name then break end
        if name == upvalue then return value end
      end
      return fn
    end
    local class = getmetatable(mtShopData()).__index
    class.SendMessage_Shop_Buy = unwrap(class.SendMessage_Shop_Buy, 'send')
    class.HandlerMessage_Shop_Buy = unwrap(class.HandlerMessage_Shop_Buy, 'handler')
    EventCenter.Broadcast = unwrap(EventCenter.Broadcast, 'broadcast')
    for _, form in pairs(package.loaded) do
      if type(form) == 'table' and rawget(form, '__worPassReceipt') then
        form._OnBuyGamePassSuccess = unwrap(form._OnBuyGamePassSuccess, 'callback')
        form.__worPassReceipt = nil
      end
    end
    _G.__WOR_PASS_PURCHASE_UI = nil
  end
  if not rawget(_G, '__WOR_PASS_PURCHASE_UI') then
    local state = {version = 2}
    _G.__WOR_PASS_PURCHASE_UI = state
    local ok, err = pcall(function()
      local shop = mtShopData()
      local class = getmetatable(shop).__index
      local function passProduct(pid)
        for _, kind in ipairs({1, 3}) do
          local act = mtActivityData():GetCurrentGamePassActData(kind)
          local common = act and act.m_CommonParamLua
          if common then
            for _, id in ipairs(common.vProductIds or {}) do
              if tonumber(id) == tonumber(pid) then return act, kind end
            end
          end
        end
      end
      local broadcast = EventCenter.Broadcast
      local function patchForm(form)
        if type(form) ~= 'table' or form.__worPassReceipt then return end
        local callback = form._OnBuyGamePassSuccess
        if type(callback) ~= 'function' then return end
        form.__worPassReceipt = true
        form._OnBuyGamePassSuccess = function(self, sku, ...)
          local product = self.m_BuyingProduct
          local matched = product and sku == 'com.zgame.' .. tostring(product.ProductId)
          local result = table.pack(callback(self, sku, ...))
          if matched and state.delivering then
            if self.m_bNeedShowUnlock and type(self._OnItemRewardClose) == 'function' then
              -- Offline entitlements may have no item-reward popup to close.
              self:_OnItemRewardClose()
            elseif not self.m_bNeedShowUnlock and
                   product ~= mtActivityData():GetCurrentGamePassProduct(1, state.delivering.kind) and
                   type(self.OnGamePassUnlock) == 'function' then
              self:OnGamePassUnlock()
            end
          end
          return table.unpack(result, 1, result.n)
        end
      end
      for _, name in ipairs({'UI/Form_GamePassUpgrade', 'UI/GamePass/Form_GamePassBuy',
        'UI/GamePass/Form_GamePassBuyNew', 'UI/GamePass/Form_GamePassBuy3List'}) do
        local loaded, form = pcall(require, name)
        if loaded then patchForm(form) end
      end
      local function patchLoadedForms()
        for name, form in pairs(package.loaded) do
          if name:find('GamePass', 1, true) and name:find('Form_', 1, true) then patchForm(form) end
        end
      end
      state.patchForms = patchLoadedForms
      local function settle()
        local pending = state.pending
        if not pending or not pending.ack then return end
        local act = passProduct(pending.pid)
        if not act or act.iActivityId ~= pending.aid then
          state.pending = nil
          return
        end
        for _, pid in ipairs((act.m_StatusData or {}).vBoughtProducts or {}) do
          if tonumber(pid) == pending.pid then
            state.pending = nil
            state.completed = (state.completed or 0) + 1
            -- Native pass forms listen for IAP delivery, not ShopBuySuccess.
            -- Wait for authoritative entitlement status before refreshing them.
            state.delivering = pending
            patchLoadedForms()
            broadcast(EventCenter, EventDefine.Shop_IAPDelivery_BuySuccess, pending.sku)
            state.delivering = nil
            broadcast(EventCenter, EventDefine.Form_Shop_Refresh)
            return
          end
        end
      end
      state.settle = settle
      local send = class.SendMessage_Shop_Buy
      class.SendMessage_Shop_Buy = function(self, pid, num, cost, show, aid, ...)
        local act, kind = passProduct(pid)
        if act then
          patchLoadedForms()
          if state.pending then
            if CS.UnityEngine.Time.realtimeSinceStartup - state.pending.time < 15 then return end
            state.pending = nil
          end
          local product = self:GetShopProductData(pid)
          state.pending = {pid = tonumber(pid), aid = act.iActivityId, kind = kind,
            sku = 'com.zgame.' .. tostring(product.ProductId),
            time = CS.UnityEngine.Time.realtimeSinceStartup}
          aid = act.iActivityId
        end
        return send(self, pid, num, cost, show, aid, ...)
      end
      local handler = class.HandlerMessage_Shop_Buy
      class.HandlerMessage_Shop_Buy = function(self, msg, rspcode, ...)
        local pending = state.pending
        if pending then
          if rspcode == nil or tonumber(rspcode) == 0 then
            pending.ack = true
          else
            state.pending = nil
            broadcast(EventCenter, EventDefine.PaymentPurchaseFailed, pending.sku)
          end
        end
        local result = table.pack(handler(self, msg, rspcode, ...))
        settle()
        return table.unpack(result, 1, result.n)
      end
      EventCenter.Broadcast = function(self, event, ...)
        local result = table.pack(broadcast(self, event, ...))
        if event == EventDefine.Act_GamePass_Update then
          local settled, errorMessage = pcall(settle)
          if not settled then state.error = tostring(errorMessage) end
        end
        return table.unpack(result, 1, result.n)
      end
      state.installed = true
    end)
    if not ok then state.error = tostring(err) end
  end
end
