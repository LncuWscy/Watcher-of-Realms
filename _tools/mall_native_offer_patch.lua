-- Historical banner shelves use the same per-product native panels as push gifts.
do
  local state = assert(rawget(_G, '__WOR_MALL_REPAIR'))
  local bannerShelves = {[199]=true, [1599]=true}
  function state.nativeOfferShelves(shop, category, shelves)
    local tid = tonumber(category.Id or category.ShopTypeId)
    if tid ~= 10 and tid ~= 150 then return shelves end
    local out = {}
    local maps = category.ShopShelfMapWithIdType
    local dynamic = maps[ShopShelfIdType.GiftPush]
    if not dynamic then dynamic = {}; maps[ShopShelfIdType.GiftPush] = dynamic end
    for _, shelf in ipairs(shelves) do
      if bannerShelves[tonumber(shelf.Id)] then
        for index, product in ipairs(shelf.ProductList or {}) do
          -- Native Service_Shop_GiftPush uses -productId for static gift views.
          -- The product remains in its original map; no wire IDs or counts change.
          local key = -tonumber(product.Id)
          local view = dynamic[key]
          if not view or not view.OfflineNativeOffer then view = {}; dynamic[key] = view end
          view.OfflineNativeOffer = true
          view.ShopShelfGiftPushId, view.ShopTypeId = key, tid
          view.Name, view.SortIndex = product.ItemsName, index
          view.ProductMap, view.ProductList = {[product.Id]=product}, {product}
          view.IsOpen, view.IsShow = true, true
          view.CheckResource = shelf.CheckResource
          view.IsNew = product.HotStatus == ShopStatuType.New
          view.IsHot = product.HotStatus == ShopStatuType.Hot
          view.RedPoint, view.HasIntegral = false, false
          out[#out+1] = view
        end
      elseif not shelf.OfflineNativeOffer then out[#out+1] = shelf end
    end
    return out
  end

  function state.createNativeOfferPanel(form, shelf)
    if not shelf or not shelf.OfflineNativeOffer then return nil end
    local panel = require('UI/Widgets/Shop/Panel_GiftPushShop')
    if not panel.OfflineOfferBuyPatched and type(panel.OnBuyPushGiftClicked)=='function' then
      local native = panel.OnBuyPushGiftClicked
      panel.OnBuyPushGiftClicked = function(self, ...)
        local source = self.m_ShopShelfData
        if not source or not source.OfflineNativeOffer then return native(self, ...) end
        local product = source.ProductList and source.ProductList[1]
        if product and state.canBuy(product) then
          -- The stock push button enters online IAP, unlike CashPurchaseByProductId
          -- which this installation already routes through authoritative 11755.
          return mtShopData():CashPurchaseByProductId(product.Id, CashBuyFormType.Shop)
        end
      end
      panel.OfflineOfferBuyPatched = true
    end
    return panel.new(form, form.m_ShopContent.transform, nil, shelf)
  end

  local service = require('UI/Services/Shop/Service_Shop_Shelf')
  local check = service.RefreshShopShelfShowWithResource
  service.RefreshShopShelfShowWithResource = function(shelf, ...)
    if shelf and bannerShelves[tonumber(shelf.Id)] then
      return shelf.IsShow and DownloadManager.DownloadFileOnDepends({'Panel_ShopGiftPush'}, ResourceType.UI)
    end
    return check(shelf, ...)
  end
  state.checkResources = service.RefreshShopShelfShowWithResource
end

-- Keep the native SetImage callback and sizing, replacing only scoped CDN I/O.
do
  local state = {loaded={}, errors={}, depth=0}
  _G.__WOR_MALL_NATIVE_ART = state
  local U = CS.UnityEngine
  local root = tostring(U.Application.streamingAssetsPath)..'/OfflineMallArt/'
  local source = tostring(CS.System.IO.File.ReadAllText(root..'manifest.lua'))
  local manifest = assert(load(source,'OfflineMallArt','t',{}))()
  local bundleFiles = {}
  for path, filename in pairs(manifest) do
    local stem = path:match('([^/]+)%.[Pp][Nn][Gg]$')
    if stem then bundleFiles[stem:lower()..'_windows.unity3d'] = filename end
  end
  local function loadSprite(filename)
    if not state.loaded[filename] then
      local ok, value = pcall(function()
        local data = CS.System.IO.File.ReadAllBytes(root..filename)
        local texture = U.Texture2D(2,2,U.TextureFormat.RGBA32,false)
        assert(U.ImageConversion.LoadImage(texture,data,false),'Invalid mall background '..filename)
        local sprite = U.Sprite.Create(texture,U.Rect(0,0,texture.width,texture.height),U.Vector2(0.5,0.5),100)
        assert(sprite, 'Mall background sprite unavailable')
        return {texture=texture,sprite=sprite}
      end)
      if not ok then
        state.errors[filename] = tostring(value)
        return nil
      end
      value.path = root..filename
      state.loaded[filename] = value
    end
    return state.loaded[filename]
  end
  -- Legacy monthly/gift panels still identify art by cached bundle name.
  -- Resolve the same sprite from the portable catalogue, not the owner's cache.
  function state.spriteForBundle(bundle)
    local filename = bundleFiles[bundle:lower()]
    if filename then return loadSprite(filename) end
  end
  local original = UIUtil.LoadSpriteFormCDN
  UIUtil.LoadSpriteFormCDN = function(path, callback, languages)
    if state.depth == 0 then return original(path, callback, languages) end
    local selected = UIUtil.ParseLanguageUrl(path, languages)
    local filename = manifest[selected] or manifest[path]
    local entry = filename and loadSprite(filename)
    if not entry then return original(path, callback, languages) end
    local sprite = entry.sprite
    if callback then callback(true,sprite,sprite.rect.width,sprite.rect.height) end
  end
  local function wrap(moduleName, method, eligible)
    local module = require(moduleName)
    local native = assert(module[method], method)
    module[method] = function(self, ...)
      if not eligible(self) then return native(self, ...) end
      state.depth = state.depth+1
      local result = table.pack(pcall(native,self,...))
      state.depth = state.depth-1
      if not result[1] then error(result[2]) end
      return table.unpack(result,2,result.n)
    end
  end
  local function gift(self)
    local shelf = self.m_ShopShelfData
    local tid = shelf and tonumber(shelf.ShopTypeId)
    return tid == 10 or tid == 90 or tid == 150
  end
  wrap('UI/Widgets/Shop/Panel_GiftPushBase','_RefreshGiftPush',gift)
  wrap('UI/Widgets/Shop/Panel_ShopShelf_ChainedGift_Pop','_RefreshView',gift)
  local function fund(self) return self.m_ShelfId==820 or self.m_ShelfId==821 or self.m_ShelfId==822 end
  wrap('UI/Widgets/Shop/Panel_GrowthFund','_InitUI',fund)
  wrap('UI/Widgets/Shop/Panel_GrowthFund','_RefreshTitleImage',fund)
  state.manifest, state.installed = manifest, true

  -- SkinStore cards call UIUtil.SetImage directly instead of the CDN loader
  -- used by gift shelves.  The old client therefore leaves ProductArt blank
  -- when running offline.  Reuse the local manifest/loader above for native
  -- skin cards, and delegate unknown art back to the shipped implementation.
  do
    local okSkin, skinPanel = pcall(require, 'UI/Panels/Shop/Panel_ShopShelf_SkinStore')
    if okSkin and type(skinPanel) == 'table' and
       type(skinPanel._SetGiftIcon) == 'function' and
       not rawget(_G, '__WOR_SKIN_STORE_ART_PATCHED') then
      _G.__WOR_SKIN_STORE_ART_PATCHED = true
      local nativeSkinIcon = skinPanel._SetGiftIcon
      skinPanel._SetGiftIcon = function(self, image, path, isover, ...)
        if image and type(path) == 'string' and path ~= '' then
          local icons = string.split(path, ';') or {}
          local selected = (isover and icons[2]) or icons[1]
          if type(selected) == 'string' and manifest[selected] then
            local loaded = false
            state.depth = state.depth + 1
            local ok = pcall(UIUtil.LoadSpriteFormCDN, selected,
              function(loadOk, sprite)
                if loadOk and sprite then
                  image.sprite = sprite
                  image.enabled = true
                  loaded = true
                end
              end)
            state.depth = state.depth - 1
            if ok and loaded then return true end
          end
        end
        return nativeSkinIcon(self, image, path, isover, ...)
      end
    end
  end
end
