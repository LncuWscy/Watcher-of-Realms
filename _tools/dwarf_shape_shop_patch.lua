do
  if not rawget(_G, '__WOR_DWARF_SHAPE_SHOP') then
    local state = {version=3, installed=false, rows={}}
    _G.__WOR_DWARF_SHAPE_SHOP = state
    local ok, why = pcall(function()
      local U = CS.UnityEngine
      local SHAPE_TAB = 10
      local function productFor(pid)
        pid = tonumber(pid) or 0
        if pid < 3101001 or pid > 3101005 then return nil end
        local product=mtShopData():GetShopProductData(pid)
        -- The 1.6.39 visibility dispatcher has no case for official shop type 310.
        if product and product.IsOpen then product.IsShow=true end
        return product
      end
      state.productFor=productFor
      local function rows()
        local result={}
        for pid=3101001,3101005 do
          local p=productFor(pid)
          if p and p.IsShow~=false then result[#result+1]=p end
        end
        state.rows=result
        return result
      end
      local form=require('UI/Form_UnityShop')
      local function restoreHidden(self)
        for key,active in pairs(self.__worShapeHidden or {}) do
          if self[key] and self[key]:Valid() then self[key]:SetActive(active) end
        end
        self.__worShapeHidden=nil
      end
      local function refreshShape(self)
        self:ClearItemAni()
        self:_ClearRefreshShelfList()
        self:_ClearOffShelfList()
        self.m_UpdateTimeTexts={}
        for _, key in ipairs({'m_Arrow','m_BlackMarketBuyToggle','m_AutoBuyButton',
          'm_CustomBtn','m_PvpSetment','m_RefreshNowButton','m_CountDown',
          'm_RefreshTime','m_Button1','m_Button2','m_Tips','m_RefreshText',
          'm_RefreshNow','m_RefreshCurrency','m_RefreshPrice','m_RefreshFree',
          'm_RefreshConfine'}) do
          if self[key] then
            self.__worShapeHidden=self.__worShapeHidden or {}
            if self.__worShapeHidden[key]==nil then
              self.__worShapeHidden[key]=self[key].activeSelf
            end
            self[key]:SetActive(false)
          end
        end
        if self.m_ResourceBar then self.m_ResourceBar:RefreshVisiable(251,252) end
        self.m_vShopData=rows()
        self.m_List:SetActive(true)
        self.m_List_InfinityGrid:ForceUpdate(#self.m_vShopData)
        self:_RefreshToggleSelect()
      end
      state.refresh=refreshShape
      local function styleTab(self)
        local tab=self.__worShapeTab
        if not tab or not tab:Valid() then return end
        if not state.iconSprite then
          local sprites=U.Resources.FindObjectsOfTypeAll(typeof(U.Sprite))
          for i=0,sprites.Length-1 do
            if sprites[i].name=='tavern_shop_btn_tob_10' then
              state.iconSprite=sprites[i]
              break
            end
          end
        end
        assert(state.iconSprite,'Official shape-shop icon is not loaded')
        local selected=self.m_CurrentIndex==SHAPE_TAB
        local icon=assert(tab.transform:Find('blackIcon'))
        local image=icon:GetComponent(typeof(U.UI.Image))
        image.sprite=state.iconSprite
        image.rectTransform.anchoredPosition=U.Vector2.zero
        image.rectTransform.sizeDelta=U.Vector2(52,47)
        image.color=U.Color(1,1,1,selected and 1 or 0.78)
        image.raycastTarget=false
        icon.gameObject:SetActive(true)
        local labels=tab:GetComponentsInChildren(typeof(CS.TextPro),true)
        for i=0,labels.Length-1 do labels[i].gameObject:SetActive(false) end
        local background=tab:GetComponent(typeof(U.UI.Image))
        if background then background.color=U.Color(1,1,1,selected and 1 or 0) end
      end
      state.styleTab=styleTab
      local function ensureTab(self)
        if self.__worShapeTab and self.__worShapeTab:Valid() then
          styleTab(self)
          return
        end
        local tab=U.Object.Instantiate(self.m_BlackMarketSelect,
          self.m_BlackMarketSelect.transform.parent,false)
        tab.name='m_OfflineShapeTab'
        tab.transform:SetSiblingIndex(self.m_BlackMarketSelect.transform:GetSiblingIndex()+1)
        local button=tab:GetComponent(typeof(U.UI.Button))
        if not button then button=tab:AddComponent(typeof(U.UI.Button)) end
        button.onClick:RemoveAllListeners()
        button.onClick:AddListener(function()
          self.m_CurrentIndex=SHAPE_TAB
          self.m_List_ScrollRect.verticalNormalizedPosition=1
          self.m_TitleList_ScrollRect.horizontalNormalizedPosition=0
          self:_Refresh()
        end)
        self.__worShapeTab=tab
        tab:SetActive(true)
        styleTab(self)
      end
      state.ensureTab=ensureTab
      local onActive=form.OnActive
      form.OnActive=function(self,...)
        local result=table.pack(onActive(self,...))
        ensureTab(self)
        return table.unpack(result,1,result.n)
      end
      local refresh=form._Refresh
      form._Refresh=function(self,...)
        ensureTab(self)
        if self.m_CurrentIndex==SHAPE_TAB then return refreshShape(self) end
        restoreHidden(self)
        return refresh(self,...)
      end
      local toggle=form._RefreshToggleSelect
      form._RefreshToggleSelect=function(self,...)
        local result=table.pack(toggle(self,...))
        if self.__worShapeTab and self.__worShapeTab:Valid() then
          self.__worShapeTab:SetActive(true)
          styleTab(self)
        end
        return table.unpack(result,1,result.n)
      end
      local bind=form._OnBindListItem
      form._OnBindListItem=function(self,cache,go,idx,...)
        if self.m_CurrentIndex~=SHAPE_TAB then return bind(self,cache,go,idx,...) end
        self.m_CurrentIndex=UnityShopSelectType.PvpShop
        local result=table.pack(pcall(bind,self,cache,go,idx,...))
        self.m_CurrentIndex=SHAPE_TAB
        if not result[1] then state.error=tostring(result[2]);error(result[2]) end
        return table.unpack(result,2,result.n)
      end
      local buy=form._BuyItem
      form._BuyItem=function(self,product,...)
        if self.m_CurrentIndex==SHAPE_TAB then
          product=productFor(product.Id)
          if product and (product.BuyNum or 0)<product.LimitNum then
            return ShowUI(UIDefines.ID_FORM_PVPSHOPPOPUP,product.Id)
          end
          return
        end
        return buy(self,product,...)
      end
      state.open=function(self)
        ensureTab(self)
        self.m_CurrentIndex=SHAPE_TAB
        self.m_TitleList_ScrollRect.horizontalNormalizedPosition=0
        refreshShape(self)
      end
      local instance=GetUIInstanceLua(UIDefines.ID_FORM_UNITYSHOP)
      if instance and instance.m_InitOK then ensureTab(instance) end
      state.installed=true
    end)
    if not ok then state.error=tostring(why) end
  end
end
