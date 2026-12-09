do
  local config = assert(rawget(_G, '__WOR_GALLERY_ROTATION_CONFIG'))
  if config.enabled and not rawget(_G, '__WOR_GALLERY_ROTATION') then
    local gallery = require('GameData/GalleryOfWarData')
    local activity = assert(getmetatable(mtActivityData()).__index)
    local form = require('UI/BattlefieldCorridor/Form_BattlefieldCorridorMain')
    local nativeRows = {}
    for _, id in ipairs(config.templates) do
      local row = CData_GalleryActivityBase:GetValue_ById(id)
      assert(row and not row:GetError() and tonumber(row.m_StageId) == 5401001,
        'Missing Gallery rotation template: ' .. tostring(id))
      nativeRows[id] = row
    end
    local journal = {}
    local state = {version = 1, periodSeconds = config.periodSeconds}
    state.current = function(timestamp)
      local now = tonumber(timestamp) or mtTimeData():GetServerTimeS()
      local cycle = math.floor((now - config.anchor) / config.periodSeconds)
      local sourceId = config.templates[cycle % #config.templates + 1]
      local startTime = config.anchor + cycle * config.periodSeconds
      local endTime = startTime + config.periodSeconds
      local issueId = config.issueBase + cycle
      assert(issueId > 0 and issueId <= 2147483647, 'Gallery rotation issue overflow')
      local source = nativeRows[sourceId]
      local row = setmetatable({m_Id = issueId, m_Beforehand = 0,
        m_StartTime = os.date('!%Y-%m-%d %H:%M:%S', startTime),
        m_EndTime = os.date('!%Y-%m-%d %H:%M:%S', endTime - 1),
        GetError = function() return false end}, {__index = function(_, key) return source[key] end})
      return row, endTime, sourceId, startTime
    end
    local function replace(target, key, value)
      assert(type(target[key]) == 'function', 'Missing Gallery method: ' .. key)
      journal[#journal + 1] = {target = target, key = key, value = rawget(target, key)}
      rawset(target, key, value)
    end
    state.rollback = function()
      for index = #journal, 1, -1 do
        local change = journal[index]
        rawset(change.target, change.key, change.value)
      end
      _G.__WOR_GALLERY_ROTATION = nil
    end
    local ok, err = pcall(function()
      replace(gallery, '_GetActivityBaseCfgByTime', function()
        local row, deadline = state.current()
        return row, deadline, nil, nil
      end)
      replace(activity, 'IsActGalleryOfWarEntranceOpen', function()
        return mtGalleryOfWarData():IsActivityBaseOpenNow()
      end)
      replace(gallery, 'RefreshInitDataIfNeeded', function(self)
        local row = state.current()
        local now = mtTimeData():GetServerTimeS()
        if self:GetIssueId() ~= row.m_Id and (not state.lastRequest or now - state.lastRequest >= 5) then
          state.lastRequest = now
          self:SendMessage_GalleryOfWar_GetInit()
        end
      end)
      local validate = gallery.ValidateCurrentFormation
      replace(gallery, 'ValidateCurrentFormation', function(self, ...)
        local row = state.current()
        if self:GetIssueId() ~= row.m_Id then
          self:RefreshInitDataIfNeeded()
          return false, '征战回廊已换期，正在刷新本期数据'
        end
        return validate(self, ...)
      end)
      replace(form, '_RefreshTime', function(self)
        local data = mtGalleryOfWarData()
        data:RefreshInitDataIfNeeded()
        local remain = data:GetCurrentActivityBaseEndRemainTime()
        self.m_CommonBack_Back:SetTime('本期剩余 ' .. mtTimeData():FormatTimeDH_HM_M(remain))
        self.m_CommonBack_Back:SetTimeVisible(true)
      end)
    end)
    if not ok then state.rollback(); error(err) end
    _G.__WOR_GALLERY_ROTATION = state
  end
end
