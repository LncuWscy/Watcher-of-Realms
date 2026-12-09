return function(runtime,read)
  local U=CS.UnityEngine
  local name=utf8.char(0x9aa8,0x6c14,0x4e4b,0x65c5)
  local state={clicks=0,guideComplete=false,placement='bottom_right'}
  runtime.entry=state
  local applyIcon=assert(load(read('entry-icon.lua'),'SkeletonEntryIcon','t',_G))()
  local function open()
    if not mtStageData():IsStagePass(1005003) then
      CS.LuaCallCS.ShowCommonTips(utf8.char(0x901a,0x5173)..' N5-3 '..utf8.char(0x540e,0x5f00,0x653e),g_var.CommonTipsShowTime)
      return false
    end
    state.clicks=state.clicks+1
    ShowUI(UIDefines.ID_FORM_LITTLESKELETONMAIN)
    runtime.manager:RequestGetInfo()
    if state.guide and state.guide.onOpen then state.guide.onOpen() end
    return true
  end
  state.open=open
  local function ensure(form)
    local button=form.m_Button_LittleSkeleton
    if button and button:Valid() then applyIcon(state,button,form);state.loaded=true;return button end
    local template=form.m_Button_CampsiteChallenge
    local nextButton=form.m_Button_PVPEntry
    if not template or not nextButton or not template:Valid() then return end
    button=U.Object.Instantiate(template,template.transform.parent,false)
    button.name='m_Button_LittleSkeleton'
    local rect=button:GetComponent(typeof(U.RectTransform))
    local original=template:GetComponent(typeof(U.RectTransform))
    local neighbor=nextButton:GetComponent(typeof(U.RectTransform))
    rect.anchoredPosition=U.Vector2(original.anchoredPosition.x-math.abs(neighbor.anchoredPosition.x-original.anchoredPosition.x),original.anchoredPosition.y)
    local effect=button.transform:Find('effect')
    if effect then effect.gameObject:SetActive(false) end
    local redpoints=button.transform:Find('GameObject')
    if redpoints then redpoints.gameObject:SetActive(false) end
    applyIcon(state,button,form)
    local labels=button:GetComponentsInChildren(typeof(U.UI.Text),true)
    for i=0,labels.Length-1 do labels[i].text=name end
    local native=assert(button:GetComponent(typeof(U.UI.Button)))
    native.onClick:RemoveAllListeners()
    native.onClick:AddListener(open)
    button:SetActive(true)
    form.m_Button_LittleSkeleton=button
    state.button=button;state.loaded=true
    state.guidePath=''
    local target=button.transform
    local t=target
    while t and t~=form.m_csui.m_uiGameObject.transform do
      state.guidePath=t.name..(state.guidePath=='' and '' or '/'..state.guidePath)
      t=t.parent
    end
    return button
  end
  local function update(form)
    if not form:IsActive() or CS.DataExchanger.Instance:IsInBattle() then return end
    ensure(form)
    if state.loaded and state.guide then state.guide.update(form) end
  end
  state.update=update
  state.guide=assert(load(read('entry-guide.lua'),'SkeletonEntryGuide','t',_G))()(runtime,read)
  local formClass=require('UI/Form_MainCity')
  for _,method in ipairs({'AfterInit','OnActive','OnUpdate'}) do
    local previous=assert(formClass[method])
    formClass[method]=function(self,...)
      local result=table.pack(previous(self,...))
      local now=U.Time.realtimeSinceStartup
      if now-(self.m_SkeletonEntryLastCheck or -10)>=0.5 then
        self.m_SkeletonEntryLastCheck=now
        local ok,why=pcall(update,self)
        if not ok then state.error=tostring(why) end
      end
      return table.unpack(result,1,result.n)
    end
  end
end
