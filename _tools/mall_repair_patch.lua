do
  if not rawget(_G, '__WOR_MALL_REPAIR') then
    local state = {version = 2}
    local predecessors = rawget(_G, '__WOR_MALL_PREDECESSORS') or {}
    local published = rawget(_G, '__WOR_MALL_PUBLISHED_PRODUCTS') or {}
    local summonGifts = {[199087]=true,[199088]=true,[199089]=true,[199090]=true}
    local function prepareSummonGift(product)
      if product and summonGifts[tonumber(product.Id)] then
        -- These one-purchase offers arrive with LimitType=0. Native ShopData
        -- otherwise discards their authoritative purchase counts on login.
        product.LimitType = ShopLimitType and ShopLimitType.Perpetual or 4
        product.SoldOutStatus = ShopSoldOutStatus and ShopSoldOutStatus.Delete or 2
      end
    end
    local function freeText() return GetCommonText(DocDefines.STR_Shop_Free) end

    function state.isFree(product)
      if type(product) ~= 'table' then return false end
      if type(product.PriceIdAndNum) == 'table' and #product.PriceIdAndNum > 0 then return false end
      if type(product.vTokenPrice) == 'table' and #product.vTokenPrice > 0 then return false end
      local store = product.StoreConfig or {}
      local sku = tostring(product.MainProductId or store.m_sProductId or '')
      return sku == 'free' or sku:match('^free&') ~= nil
    end

    function state.prepareProduct(product)
      prepareSummonGift(product)
      local pid = tonumber(product.Id)
      if predecessors[pid] then product.PreProduct = predecessors[pid] end
      -- Offline historical offers have no live event clock. Keep all other
      -- native eligibility/limit fields intact, including the chain edges.
      product.BeginTime, product.EndTime, product.RealEndTime = 0, 0, 0
      product.ShowEndTime = false
      return product
    end

    function state.chainUnlocked(product)
      local pid = tonumber(product.Id)
      local pre = predecessors[pid] or tonumber(product.PreProduct) or 0
      if pre > 0 and tonumber(product.OptProductType) == 1 then
        local parent = mtShopData():GetShopProductData(pre)
        if not parent or (tonumber(parent.LimitNum) or 0) <= 0 or
           (tonumber(parent.BuyNum) or 0) < parent.LimitNum then return false end
      end
      return true
    end

    function state.canBuy(product)
      local level = mtPlayerData():GetLevel()
      if level < (tonumber(product.BuyMinLevel) or 1) or
         level > (tonumber(product.BuyMaxLevel) or 100) then return false end
      local limit, bought = tonumber(product.LimitNum) or 0, tonumber(product.BuyNum) or 0
      if limit > 0 and bought >= limit then return false end
      return state.chainUnlocked(product)
    end


    local service = require('UI/Services/Shop/Service_Shop_Product')
    local shelfService = require('UI/Services/Shop/Service_Shop_Shelf')
    local nativeResources = assert(shelfService.RefreshShopShelfShowWithResource)
    local giftShelves = {[199]=true,[1599]=true,[1899]=true,[2499]=true,[9401]=true}
    shelfService.RefreshShopShelfShowWithResource = function(shelf, ...)
      if shelf and giftShelves[tonumber(shelf.Id)] then
        if not shelf.IsShow then return false end
        return DownloadManager.DownloadFileOnDepends(
          {'Panel_ShopShelf_Gift','Form_ConstGiftDetail'}, ResourceType.UI)
      end
      return nativeResources(shelf, ...)
    end
    state.checkResources = shelfService.RefreshShopShelfShowWithResource
    local nativeShow = assert(service.IsProductShow)
    local shop = mtShopData()
    local meta = shop and getmetatable(shop)
    local shopClass = meta and meta.__index
    if type(shopClass) == 'table' and type(shopClass._RefreshShopData) == 'function' then
      local refreshData = shopClass._RefreshShopData
      shopClass._RefreshShopData = function(self, rows, ...)
        for _, row in pairs(rows or {}) do
          if summonGifts[tonumber(row.iProductId)] then
            prepareSummonGift(self:GetShopProductData(row.iProductId))
          end
        end
        return refreshData(self, rows, ...)
      end
    end
    function state.rebuildShelf(shelf)
      local products = {}
      for pid, product in pairs(shelf.ProductMap or {}) do
        if published[tonumber(pid)] and type(product) == 'table' then
          state.prepareProduct(product)
          -- The server publishes these historical definitions deliberately.
          -- Expired client configuration must not close an otherwise valid offer.
          product.IsOpen = true
          local view = product
          if not product.CanBuyWithToken then
            -- Bypass only the platform's storefront filter, not payment data.
            view = setmetatable({CanBuyWithToken=true}, {__index=product})
          end
          product.IsShow = nativeShow(view) and state.chainUnlocked(product)
          if product.IsShow then products[#products + 1] = product end
        end
      end
      table.sort(products, function(a,b)
        local ai, bi = tonumber(a.Index) or 0, tonumber(b.Index) or 0
        if ai == bi then return tonumber(a.Id) < tonumber(b.Id) end
        return ai < bi
      end)
      shelf.ProductList = products
      return products
    end

    local gift = require('UI/Panels/Shop/Panel_ShopShelf_Gift')
    local bind = assert(gift._OnBindItem)
    gift._OnBindItem = function(self, cache, go, index, ...)
      local result = table.pack(bind(self, cache, go, index, ...))
      -- The shipped prefab has an untranslated literal "Soldout" fallback.
      local label = cache:GameObject('c_Image_Soldout').transform:Find('Text_Soldout')
      if label then
        local text = label:GetComponent(typeof(CS.UnityEngine.UI.Text))
        if text then text.text = GetCommonText(DocDefines.STR_Shop_Buy_SoldOut) end
      end
      return table.unpack(result, 1, result.n)
    end
    local refresh = assert(service.RefreshProductPrice)
    service.RefreshProductPrice = function(product, image, text, ...)
      local result = table.pack(refresh(product, image, text, ...))
      if text and state.isFree(product) then
        text.text = freeText()
        if image and image.gameObject then image.gameObject:SetActive(false) end
      end
      return table.unpack(result, 1, result.n)
    end
    local refreshWithToken = assert(service.RefreshProductPriceWithWCurrency)
    service.RefreshProductPriceWithWCurrency = function(product, cache, ...)
      local result = table.pack(refreshWithToken(product, cache, ...))
      if cache and state.isFree(product) then
        cache:Text('c_Text_Price').text = freeText()
        cache:GameObject('c_Image_Currency_Icon'):SetActive(false)
        cache:GameObject('c_Text_WCurrency'):SetActive(false)
      end
      return table.unpack(result, 1, result.n)
    end
    _G.__WOR_MALL_REPAIR = state
  end
end
