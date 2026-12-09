do
  if not rawget(_G, '__WOR_SKIN_RETURN_PATCHED') then
    local ok, err = pcall(function()
      local root = tostring(CS.UnityEngine.Application.streamingAssetsPath) .. '/OfflineSkinSaleArt/'
      local manifest = {
        ['zgame/activity/SkinShop/shop_skincard_skin236311_260618_all.png'] = 'shop_skincard_skin236311_260618_all_windows.unity3d',
        ['zgame/activity/SkinShop/shop_skincard_skin1402_260613_all.png'] = 'shop_skincard_skin1402_260613_all_windows.unity3d',
        ['zgame/activity/SkinShop/shop_skincard_skin1303_260613_all.png'] = 'shop_skincard_skin1303_260613_all_windows.unity3d',
        ['zgame/activity/SkinShop/shop_skincard_skin_bundle02_all.png'] = 'shop_skincard_skin_bundle02_all_windows.unity3d',
        ['zgame2048/activity/SkinDiscount/activity_skindiscount_12_all.png'] = 'activity_skindiscount_12_all_windows.unity3d',
      }
      local loaded = {}
      local originalLoad = UIUtil.LoadSpriteFormCDN
      UIUtil.LoadSpriteFormCDN = function(path, callback, languages)
        local name = manifest[path]
        if not name then return originalLoad(path, callback, languages) end
        if not loaded[name] then
          local bundle = CS.UnityEngine.AssetBundle.LoadFromFile(root .. name)
          if bundle then
            local names = bundle:GetAllAssetNames()
            for i = 0, names.Length - 1 do
              local asset = tostring(names[i])
              if asset:match('%.png$') then
                local sprite = bundle:LoadAsset(asset, typeof(CS.UnityEngine.Sprite))
                if sprite then loaded[name] = {bundle=bundle, sprite=sprite}; break end
              end
            end
          end
        end
        local row = loaded[name]
        if row then
          if callback then callback(true, row.sprite, row.sprite.rect.width, row.sprite.rect.height) end
          return
        end
        return originalLoad(path, callback, languages)
      end
      _G.__WOR_SKIN_RETURN_ART = loaded
      local page = require('UI/ActivitySkindiscount/ActPage_ActSkindiscount')
      local function managed(self)
        local act = self.m_actPage_data
        local id = act and tonumber(act.iActivityId) or 0
        return id >= 1900000000 and id < 1900200000
      end
      local click = page._OnProductClicked
      page._OnProductClicked = function(self, row, ...)
        if managed(self) and row and row.Product then
          local item = mtActivityData():GetSkinDiscountSelectItem(row.Product.uiProductId)
            or (row.Product.vProductItemList and row.Product.vProductItemList[1])
          local data = mtShopData():GetShopProductData(row.Product.uiProductId)
          local art = item and mtActivityData():GetSkinDiscountProductCDNRes(item.iID)
          if data and art then data.ProductArt = art end
          -- Freeze the offer when opening confirmation, never when submitting it.
          _G.__WOR_SKIN_RETURN_PENDING = {
            pid = row.Product.uiProductId, aid = self.m_actPage_data.iActivityId}
        end
        return click(self, row, ...)
      end
      local shop = mtShopData()
      local class = getmetatable(shop).__index
      local send = class.SendMessage_Shop_Buy
      class.SendMessage_Shop_Buy = function(self, pid, num, cost, show, aid, ...)
        local pending = rawget(_G, '__WOR_SKIN_RETURN_PENDING')
        if pending and tonumber(pid) == tonumber(pending.pid) then
          aid = pending.aid
          _G.__WOR_SKIN_RETURN_PENDING = nil
        end
        return send(self, pid, num, cost, show, aid, ...)
      end
      _G.__WOR_SKIN_RETURN_PATCHED = true
    end)
    if not ok then _G.__WOR_SKIN_RETURN_ERROR = tostring(err) end
  end
end

do
  if not rawget(_G,'__WOR_SKIN_CARD_ASPECT_V2') then
    local state={}
    _G.__WOR_SKIN_CARD_ASPECT=state
    _G.__WOR_SKIN_CARD_ASPECT_V2=state
    local ok,why=pcall(function()
      local page=require('UI/ActivitySkindiscount/ActPage_ActSkindiscount')
      local original=page._RefreshProduct
      page._RefreshProduct=function(self,row,...)
        local result=original(self,row,...)
        local act=self.m_actPage_data
        local id=act and tonumber(act.iActivityId)or 0
        if id>=1900000000 and id<1900200000 and row and row.Cache then
          local image=row.Cache:Image('c_skin')
          if image then image.preserveAspect=true end
        end
        return result
      end
      local refresh=page._Refresh
      page._Refresh=function(self,...)
        local result=refresh(self,...)
        local act=self.m_actPage_data
        if act and act.sActivityPic=='local/skin-sale-scene/204812.png' and self.m_spine then
          self.m_spine:SetActive(false)
        end
        return result
      end
      state.installed=true
    end)
    if not ok then state.error=tostring(why)end
  end
end

do
  if not rawget(_G,'__WOR_SKIN_ALL_PREVIEW') then
    local state={}
    _G.__WOR_SKIN_ALL_PREVIEW=state
    local ok,why=pcall(function()
      local partial=require('GameData/ActivityDataImpl/ActivityData_SkinDiscount')
      local hall=partial.__ActDataNeedShowInActivityHall
      partial.__ActDataNeedShowInActivityHall=function(self,...)
        local list=hall(self,...)or{}
        local seen={}
        for _,a in ipairs(list)do seen[a.iActivityId]=true end
        for id,act in pairs(self.m_ActData159 or{})do
          if tonumber(id)>=1900100000 and tonumber(id)<1900200000 and
             act.iShowActivityControl and act:IsValidByProcess() and not seen[id]then
            list[#list+1]=act;seen[id]=true
          end
        end
        return list
      end
      local page=require('UI/ActivitySkindiscount/ActPage_ActSkindiscount')
      local active=page.OnActive
      page.OnActive=function(self,...)
        local data=self.m_actPage_data
        local id=data and tonumber(data.iActivityId)or 0
        if id>=1900100000 and id<1900200000 then
          local activity=mtActivityData()
          activity.m_CurrentActData159=data
          state.waiting=id
          local msg=MTTDProto.Cmd_Act_SkinDiscount_SelectItem_CS()
          msg.iActivityId=id;msg.uiProductId=0
          mtNetworkManager():SendMessage(msg)
        end
        return active(self,...)
      end
      local clicked=page._OnProductClicked
      page._OnProductClicked=function(self,row,...)
        if state.waiting then return end
        return clicked(self,row,...)
      end
      local selected=partial._HandlerMessage_SkinDiscount_SelectItem_CS
      local function receive(self,msg,code,...)
        if msg and (tonumber(msg.uiProductId)or 0)==0 and state.waiting==tonumber(msg.iActivityId)then
          state.waiting=nil
        end
        return selected(self,msg,code,...)
      end
      partial._HandlerMessage_SkinDiscount_SelectItem_CS=receive
      mtActivityData().class._HandlerMessage_SkinDiscount_SelectItem_CS=receive
      state.installed=true
    end)
    if not ok then state.error=tostring(why)end
  end
end

do
  if not rawget(_G,'__WOR_SKIN_STATUS_REFRESH') or not __WOR_SKIN_STATUS_REFRESH.installed then
    local state={}
    _G.__WOR_SKIN_STATUS_REFRESH=state
    local ok,why=pcall(function()
      local activity=mtActivityData()
      local partial=(activity.m_CurrentActivityParticalClasses and activity.m_CurrentActivityParticalClasses[159])
        or require('GameData/ActivityDataImpl/ActivityData_SkinDiscount')
      local original=partial.__OnPushActivityRemove
      state.original=original
      partial.__OnPushActivityRemove=function(self,id,...)
        local number=tonumber(id) or 0
        local act=self.m_CurrentActData159
        if number>=1900000000 and number<1900200000 and act and tonumber(act.iActivityId)==number then
          self.m_CurrentActData159=nil
        end
        local result=original(self,id,...)
        return result
      end
      local page=require('UI/ActivitySkindiscount/ActPage_ActSkindiscount')
      local refresh=page._Refresh
      page._Refresh=function(self,...)
        local act=self.m_actPage_data
        local id=act and tonumber(act.iActivityId) or 0
        if id>=1900000000 and id<1900200000 and not mtActivityData():GetSkinDiscountActivityId() then
          for i=1,3 do if self['m_Skin'..i]then self['m_Skin'..i]:SetActive(false)end end
          return
        end
        return refresh(self,...)
      end
      -- These exact official pack rows have untranslated placeholder names.
      -- Use a neutral local label, without changing their configured contents.
      local get=CData_Item.GetValue_ByItemId
      state.itemGetter=get
      CData_Item.GetValue_ByItemId=function(self,id,...)
        local cfg=get(self,id,...)
        if (tonumber(id)==30973 or tonumber(id)==30974) and cfg and not cfg:GetError() then
          cfg.m_mItemName='\233\153\132\232\181\160\232\181\132\230\186\144\231\164\188\229\140\133'
        end
        return cfg
      end
      CData_Item:GetValue_ByItemId(30973)
      CData_Item:GetValue_ByItemId(30974)
      state.installed=true
    end)
    if not ok then state.error=tostring(why) end
  end
end

do
  if not rawget(_G,'__WOR_OFFICIAL_SKIN_PNGS') then
    local state={loaded={},errors={}}
    _G.__WOR_OFFICIAL_SKIN_PNGS=state
    local ok,why=pcall(function()
      local U=CS.UnityEngine
      local root=tostring(U.Application.streamingAssetsPath)..'/OfflineSkinSaleArt/'
      local text=tostring(CS.System.IO.File.ReadAllText(root..'official_pngs.lua'))
      local manifest=assert(load(text,'OfficialSkinPNGManifest','t',{}))()
      local original=UIUtil.LoadSpriteFormCDN
      UIUtil.LoadSpriteFormCDN=function(path,callback,languages)
        local selected=UIUtil.ParseLanguageUrl(path,languages)
        local filename=manifest[selected] or manifest[path]
        if not filename then return original(path,callback,languages) end
        if not state.loaded[filename] then
          local success,row=pcall(function()
            local data=CS.System.IO.File.ReadAllBytes(root..filename)
            local texture=U.Texture2D(2,2,U.TextureFormat.RGBA32,false)
            assert(U.ImageConversion.LoadImage(texture,data,false),'Invalid official PNG '..filename)
            texture.name=filename
            local sprite=U.Sprite.Create(texture,U.Rect(0,0,texture.width,texture.height),U.Vector2(0.5,0.5),100)
            assert(sprite,'Official PNG sprite creation failed')
            return {texture=texture,sprite=sprite}
          end)
          if not success then
            state.errors[filename]=tostring(row)
            return original(path,callback,languages)
          end
          state.loaded[filename]=row
        end
        local sprite=state.loaded[filename].sprite
        if callback then callback(true,sprite,sprite.rect.width,sprite.rect.height) end
      end
      state.manifest=manifest
      state.installed=true
    end)
    if not ok then state.error=tostring(why) end
  end
end
