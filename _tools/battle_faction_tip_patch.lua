-- BattleHeroCard is native C# in this client, not Form_LordCampExplain.
do
  local previous = rawget(_G, "__WOR_BATTLE_FACTION_TIP")
  if previous and previous.stop then previous.stop() end

  local state = {version = 5, opens = 0, closes = 0}
  _G.__WOR_BATTLE_FACTION_TIP = state
  local ok, err = pcall(function()
    local UE = CS.UnityEngine
    local UI = UE.UI
    local cardClass = CS.BattleHeroCard
    xlua.private_accessible(cardClass)
    xlua.private_accessible(CS.UI.UISystem)

    local function cardInstance()
      -- Normal battles own their card directly; static instances are GVG/TC only.
      if state.stack then
        local form = state.stack:GetUIById(state.formId)
        if form ~= nil then return form.m_BattleHeroCard end
        state.stack = nil
      end
      local groups = CS.UI.UISystem.Instance.m_groups:GetEnumerator()
      while groups:MoveNext() do
        local stacks = groups.Current.Value.Stacks:GetEnumerator()
        while stacks:MoveNext() do
          local stack = stacks.Current.Value
          local forms = stack.UIs:GetEnumerator()
          while forms:MoveNext() do
            local entry = forms.Current
            if entry.Value:GetType().FullName == "Form_Battle" then
              state.stack = stack
              state.formId = entry.Key
              return entry.Value.m_BattleHeroCard
            end
          end
        end
      end
      return xlua.access(cardClass, "instance") or
        xlua.access(cardClass, "tc_instance")
    end

    local function close(binding)
      if binding.panel ~= nil then binding.panel:SetActive(false) end
      state.closes = state.closes + 1
    end

    local function makeCloseButton(binding, root, title)
      local go = UE.GameObject("WOR_FactionTip_Close",
        typeof(UE.RectTransform), typeof(UI.Image), typeof(UI.Button))
      go.transform:SetParent(root, false)
      local rt = go.transform
      rt.anchorMin = UE.Vector2(1, 1)
      rt.anchorMax = UE.Vector2(1, 1)
      rt.pivot = UE.Vector2(1, 1)
      rt.anchoredPosition = UE.Vector2(-12, -12)
      rt.sizeDelta = UE.Vector2(48, 48)
      local image = go:GetComponent(typeof(UI.Image))
      image.color = UE.Color(0, 0, 0, 0)
      image.raycastTarget = true
      local labelGO = UE.GameObject("Label", typeof(UE.RectTransform))
      labelGO.transform:SetParent(rt, false)
      local labelRT = labelGO.transform
      labelRT.anchorMin = UE.Vector2.zero
      labelRT.anchorMax = UE.Vector2.one
      labelRT.sizeDelta = UE.Vector2.zero
      local label = labelGO:AddComponent(typeof(UI.Text))
      label.font = title.font
      label.fontSize = 30
      label.alignment = UE.TextAnchor.MiddleCenter
      label.color = UE.Color(0.85, 0.83, 0.76, 1)
      label.text = "X"
      label.raycastTarget = false
      binding.closeHandler = UE.Events.UnityAction(function() close(binding) end)
      local button = go:GetComponent(typeof(UI.Button))
      button.onClick:AddListener(binding.closeHandler)
      binding.closeButton = button
    end

    local function controls(binding)
      if binding.root ~= nil then return true end
      local holder = binding.panel:GetComponent(typeof(CS.SubPrefabHolder))
      local instance = holder and holder.SubInstance
      if instance == nil then return false end
      local root = instance.transform:Find("m_RootFactionInf")
      if root == nil then error("Battle_Faction_Tip/m_RootFactionInf missing") end
      binding.root = root
      binding.prefab = instance
      binding.title = root:Find("FactionHeadInf/m_FactionName"):
        GetComponent(typeof(UI.Text))
      binding.icon = root:Find("FactionHeadInf/m_FactionHeadIcon"):
        GetComponent(typeof(UI.Image))
      binding.items = {}
      binding.details = {}
      for i = 1, 3 do
        local item = root:Find("ScrollViewFac/ViewPortFac/ContentFac/m_item" .. i)
        binding.items[i] = item.gameObject
        binding.details[i] = item:Find("m_leaderDetail" .. i):
          GetComponent(typeof(UI.Text))
      end
      -- Native CheckFactionTip returns early while this reference is null.
      binding.card.m_RectImageBg = root
      makeCloseButton(binding, root, binding.title)
      return true
    end

    local function show(binding, index, refresh)
      local list = binding.card.m_vFactionList
      if list == nil or index >= list.Count then return false end
      if not controls(binding) then return false end
      if not refresh and binding.selected == index and binding.panel.activeSelf then
        close(binding)
        return true
      end
      local lord = list[index]
      local level = math.max(1, tonumber(lord.iSkillLevel) or 1)
      local skillId = tonumber(lord.iSkillID)
      local cfg = CData_HeroFactionKingSkill:
        GetValue_ByFactionKingSkillAndLevel(skillId, level)
      local id, skillLevel
      if cfg and not cfg:GetError() then
        local ids = cfg.m_SkillID
        id = type(ids) == "table" and (ids[0] or ids[1]) or ids
        skillLevel = 1
      else
        -- Compatibility for battles created before the server group-ID fix.
        id = skillId
        skillLevel = level
      end
      local skill = CData_Skill:GetValue_ByIDAndSkillLevel(id, skillLevel)
      if not skill or skill:GetError() then
        error("battle faction description config missing: " .. tostring(id))
      end
      local text = SkillDesMatchReplace(skill.m_ID, skill.m_mSkillSimpleDesc, skillLevel)
      if type(text) ~= "string" or text == "" then
        error("battle faction description empty")
      end
      local faction = mtHeroData():GetFactionConfigById(lord.iFaction)
      binding.title.text = faction and not faction:GetError() and
        faction.m_mFactionName or (cfg and cfg.m_mName) or ""
      binding.title.enabled = true
      if faction and not faction:GetError() and faction.m_FactionBigIcon then
        binding.icon:SetAtlasSprite("Atlas_Common", faction.m_FactionBigIcon)
      end
      local rows = string.split(text, "\n")
      for i = 1, 3 do
        binding.details[i].text = rows[i] or ""
        binding.details[i].enabled = true
        binding.items[i]:SetActive(type(rows[i]) == "string" and rows[i] ~= "")
      end
      binding.selected = index
      binding.skillSignature = tostring(lord.iSkillID) .. ":" ..
        tostring(lord.iSkillLevel) .. ":" .. tostring(lord.iFaction)
      binding.openFrame = UE.Time.frameCount
      binding.panel:SetActive(true)
      UI.LayoutRebuilder.ForceRebuildLayoutImmediate(binding.root)
      state.opens = state.opens + 1
      state.last = {index = index, faction = tonumber(lord.iFaction),
        skill = skillId, level = level, title = binding.title.text,
        description = text}
      state.error = nil
      return true
    end

    local function bind(card)
      local form = card.m_UiFormBattle
      if form == nil or form.m_FactionPanelInf == nil then return nil end
      local binding = {card = card, form = form, panel = form.m_FactionPanelInf,
        buttons = {}, original = {}, handlers = {}}
      for index = 0, 1 do
        local button = index == 0 and form.m_ButtonFaction1_Button or
          form.m_ButtonFaction2_Button
        if button ~= nil then
          local name = index == 0 and "OnFaction1Clicked" or "OnFaction2Clicked"
          local original = CS.System.Delegate.CreateDelegate(
            typeof(UE.Events.UnityAction), card, name)
          local selectedIndex = index
          local handler = UE.Events.UnityAction(function()
            local shown, reason = pcall(show, binding, selectedIndex)
            if not shown then state.error = tostring(reason) end
          end)
          -- Only replace the two native tooltip callbacks; retain other listeners.
          button.onClick:RemoveListener(original)
          button.onClick:AddListener(handler)
          binding.buttons[index + 1] = button
          binding.original[index + 1] = original
          binding.handlers[index + 1] = handler
        end
      end
      if binding.panel.activeInHierarchy then show(binding, 0) end
      return binding
    end

    local function unbind(binding)
      for index, button in pairs(binding.buttons) do
        if button ~= nil then
          button.onClick:RemoveListener(binding.handlers[index])
          button.onClick:RemoveListener(binding.original[index])
          button.onClick:AddListener(binding.original[index])
        end
      end
      if binding.closeButton ~= nil then UE.Object.Destroy(binding.closeButton.gameObject) end
    end

    local function tick()
      local frame = UE.Time.frameCount
      if state.frame == frame then return end
      state.frame = frame
      local binding = state.binding
      if binding and binding.root ~= nil and binding.panel ~= nil and binding.panel.activeInHierarchy then
        if UE.Input.GetKeyDown(UE.KeyCode.Escape) then close(binding) end
        if frame ~= binding.openFrame and UE.Input.GetMouseButtonDown(0) then
          local p = UE.Input.mousePosition
          local point = UE.Vector2(p.x, p.y)
          local canvas = binding.panel:GetComponentInParent(typeof(UE.Canvas))
          local camera = canvas and canvas.worldCamera
          local inside = UE.RectTransformUtility.RectangleContainsScreenPoint(
            binding.root, point, camera)
          for _, button in pairs(binding.buttons) do
            inside = inside or UE.RectTransformUtility.RectangleContainsScreenPoint(
              button.transform, point, camera)
          end
          if not inside then close(binding) end
        end
      end
      local now = UE.Time.realtimeSinceStartup
      if now < (state.nextScan or 0) then return end
      state.nextScan = now + 0.15
      local card = cardInstance()
      if card == nil then state.binding = nil return end
      local panel = card.m_UiFormBattle and card.m_UiFormBattle.m_FactionPanelInf
      local replaced = false
      if binding and binding.prefab ~= nil and panel ~= nil then
        local holder = panel:GetComponent(typeof(CS.SubPrefabHolder))
        replaced = holder ~= nil and holder.SubInstance ~= binding.prefab
      end
      if not binding or binding.card ~= card or binding.panel ~= panel or
         (binding.prefab and binding.root == nil) or replaced then
        if binding then unbind(binding) end
        state.binding = bind(card)
        binding = state.binding
      end
      if binding then
        -- OnActive can reset native callbacks on a reused card/prefab.
        for index, button in pairs(binding.buttons) do
          if button ~= nil then
            button.onClick:RemoveListener(binding.original[index])
            button.onClick:RemoveListener(binding.handlers[index])
            button.onClick:AddListener(binding.handlers[index])
          end
        end
        if binding.panel.activeInHierarchy then
          local list = card.m_vFactionList
          local index = binding.selected or 0
          if list and index < list.Count then
            local lord = list[index]
            local signature = tostring(lord.iSkillID) .. ":" ..
              tostring(lord.iSkillLevel) .. ":" .. tostring(lord.iFaction)
            if binding.root == nil or binding.title.text == "" or
               signature ~= binding.skillSignature then
              show(binding, index, true)
            end
          end
        end
      end
    end

    state.callback = UE.Canvas.WillRenderCanvases(function()
      local success, reason = pcall(tick)
      if not success then state.error = tostring(reason) end
    end)
    state.stop = function()
      UE.Canvas.willRenderCanvases("-", state.callback)
      local binding = state.binding
      if binding then unbind(binding) end
    end
    state.show = function(index)
      if state.binding then return show(state.binding, index) end
      return false
    end
    UE.Canvas.willRenderCanvases("+", state.callback)
    tick()
    state.installed = true
  end)
  if not ok then state.error = tostring(err) end
end
