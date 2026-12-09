do
  local previous = rawget(_G, '__WOR_ACCOUNT_SETTINGS_LOCAL')
  if not previous or previous.version ~= 5 then
    local state = {version=5, clicks=0}
    local ok, err = pcall(function()
      local panel = require('UI/Widgets/PlayerDetail/Panel_AccountSetting')
      local accountClass = getmetatable(mtAccountData()).__index
      local questClass = getmetatable(mtQuestData()).__index
      local questId = 300451

      local function claimed()
        local quests = mtQuestData()
        local quest = quests:GetQuestDatById(questId)
        -- Claimed quests leave the active map and move into m_QuestOvers.
        return quests:IsQuestOver(questId) or
          (quest ~= nil and quest.m_State == QuestState.QuestState_Over)
      end

      local function active(go, value)
        if go then go:SetActive(value) end
      end

      local labels = {
        GooglePlayReal='STR_AccountBind_lyd01',
        Google='STR_AccountBind_30',
        Facebook_Android='STR_AccountBind_28',
        VK='STR_AccountBind_29',
        GameCenter='STR_AccountBind_32',
        Apple='STR_AccountBind_31',
        Email='STR_MAIL_112',
      }

      local function render(self)
        if not self.m_AccountPanel then return end
        local got = claimed()
        active(self.m_AccountPanel, true)
        active(self.m_EmailMask, false)
        active(self.m_Reward, true)
        active(self.m_ButtonBindReward, not got)
        active(self.m_RewardClaimed, got)
        active(self.m_BindRewardRemind, not got)
        active(self.m_EmailAccountRedPoint, not got)
        active(self.m_SafeLockRedPoint, not got)
        active(self.m_EmailAccountRedPoint.transform.parent.gameObject, not got)
        active(self.m_SafeLockRedPoint.transform.parent.gameObject, not got)
        self.m_SafetyLockAccount_Text.text = got and '已领取' or ''
        local config = CData_Quest:GetValue_ByID(questId)
        local diamonds = assert(config.m_QuestRewards:match('4,(%d+)'))
        self.m_RewardTips_Text.text = got and '绑定奖励已领取' or
          ('绑定奖励：' .. diamonds .. '钻石')
        self.m_BindQuestType = 3
        for platform, label in pairs(labels) do
          local row = self.m_Account and self.m_Account[AccountPlatformDefine[platform]]
          if row then
            row.c_BindName.text = GetCommonText(DocDefines[label])
            row.c_Text.text = got and '已领取' or ''
            row.c_arrow.enabled = not got
          end
        end
        state.lastClaimed = got
      end

      local function refreshOpenPanel()
        local form = GetUIInstanceLua(UIDefines.ID_FORM_PLAYERDETAIL)
        local instance = form and form.m_Panels and form.m_Panels.AccountSetting
        if instance then render(instance) end
        if form and form._RefreshAccountRedPoint then form:_RefreshAccountRedPoint() end
      end

      local function claimReward(self)
        if claimed() then refreshOpenPanel();return false end
        local now = CS.UnityEngine.Time.realtimeSinceStartup
        if state.pendingAt and now-state.pendingAt < 5 then return false end
        state.pendingAt = now
        state.clicks = state.clicks + 1
        mtQuestData():SendMessage_Quest_TakeReward(questId, 0)
        return true
      end

      local refresh = assert(panel._PanelInit)
      panel._PanelInit = function(self, ...)
        local result = table.pack(refresh(self, ...))
        render(self)
        return table.unpack(result, 1, result.n)
      end
      panel.UpdateAccountInfo = render
      panel._RefreshEmailBindingInfo = render
      local safetyRefresh = assert(panel._RefreshSafetyLockInfo)
      panel._RefreshSafetyLockInfo = function(self, ...)
        local result = table.pack(safetyRefresh(self, ...))
        render(self)
        return table.unpack(result, 1, result.n)
      end
      for _, name in ipairs({
        'OnBindGooglePlayRealClicked', 'OnBindGooglePlayClicked',
        'OnBindFacebookClicked', 'OnBindVKClicked', 'OnBindAppSignInClicked',
        'OnBindGameCenterClicked', 'OnBindEmailClicked', 'OnBtnSafetyLockClicked',
        'OnBtnSafetyLockInfoClicked', 'OnBindRewardClicked', 'OnButtonBindRewardClicked',
        'OnIOSUnbindClicked',
      }) do
        assert(type(panel[name]) == 'function', name .. ' missing')
        panel[name] = claimReward
      end

      accountClass.ShowSafetyLockRedPointOnAccount = function()return not claimed()end
      accountClass.ShowSafetyLockRedPointOnPlayer = function()return not claimed()end
      local takeReward = assert(questClass.HandlerMessage_Quest_TakeReward)
      questClass.HandlerMessage_Quest_TakeReward = function(self, ...)
        local result = table.pack(takeReward(self, ...))
        refreshOpenPanel()
        return table.unpack(result, 1, result.n)
      end
      state.listener = EventCenter:AddListener(EventDefine.Refresh_QuestList,
        refreshOpenPanel, state)
      state.render = render
      state.claimed = claimed
      state.claimReward = claimReward
      state.installed = true
      refreshOpenPanel()
    end)
    if not ok then state.error = tostring(err) end
    _G.__WOR_ACCOUNT_SETTINGS_LOCAL = state
  end
end
