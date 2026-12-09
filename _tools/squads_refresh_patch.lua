-- Image callbacks belong to the latest binding, including across recycled cards.
do
  local card = require('UI/Widgets/HeroCardContent')
  if not card.__offlineBindingV1 then
    local cache = {}
    local bindings = setmetatable({}, {__mode='k'})
    local function valid(value)
      return value ~= nil and value:Valid()
    end
    local function restore(image)
      if not valid(image) then return end
      local current = bindings[image]
      if current and valid(current.sprite) then
        image.sprite = current.sprite
        image.enabled = true
      else
        image.enabled = false
      end
    end
    card.SetSprite = function(self, image, atlas, name)
      if atlas == nil or name == nil or not valid(image) then return end
      self.m_SpriteMap = self.m_SpriteMap or {}
      self.m_SpriteMap[image] = name
      local key = tostring(atlas) .. '\0' .. tostring(name)
      local current = bindings[image]
      if current and current.key == key and current.pending then return end
      local sprite = cache[key]
      if valid(sprite) then
        bindings[image] = {key=key, sprite=sprite}
        if image.sprite ~= sprite then image.sprite = sprite end
        image.enabled = true
        return
      end
      local request = {key=key, pending=true}
      bindings[image] = request
      image.enabled = false
      image:SetAtlasSprite(atlas, name, function(_, loaded)
        request.pending = false
        if valid(loaded) then cache[key] = loaded end
        if bindings[image] == request then request.sprite = loaded end
        -- SetAtlasSprite can assign before calling us. Undo stale completion.
        restore(image)
      end)
    end
    card.__offlineBindingV1 = true
  end
end

-- The arena keeps manual selection in its local camp manager, unlike 10403.
-- Carry that selection in the existing typed start request as well.
do
  local pvp = mtPVPData()
  local cls = getmetatable(pvp).__index
  if not cls.__offlineManualFormationV1 then
    local snapshot
    local form = require('UI/Form_Squads')
    local startForm = form.OnStartGameButtonClicked
    form.OnStartGameButtonClicked = function(self, ...)
      local previous = snapshot
      if self.m_StageType == CHAPTERTYPE.Pvp then
        local members = {}
        for squad,rows in ipairs(self.m_TeamDataList or {}) do
          for _,row in ipairs(rows) do
            if (row.m_iHeroID or 0) > 0 then
              members[#members+1] = {iHeroId=row.m_iHeroID,iSquadId=squad,
                                    iLordPosition=row.m_IsLord and 1 or 0}
            end
          end
        end
        snapshot = {stage=self.m_BattleStageId,members=members}
      end
      local result = table.pack(pcall(startForm, self, ...))
      snapshot = previous
      if not result[1] then error(result[2], 0) end
      return table.unpack(result, 2, result.n)
    end
    local start = cls.SendStartChallenge
    cls.SendStartChallenge = function(self, ...)
      if not snapshot then return start(self, ...) end
      local selected = snapshot
      local network = mtNetworkManager()
      local old = rawget(network, 'SendMessage')
      local send = network.SendMessage
      network.SendMessage = function(net, request, ...)
        if request.iStageId == selected.stage
            and math.floor((request.iStageId or 0)/1000) == 6001
            and (request.iAutoFightSetNum or 0) == 0 then
          request.vFightHeros = selected.members
        end
        return send(net, request, ...)
      end
      local result = table.pack(pcall(start, self, ...))
      network.SendMessage = old
      if not result[1] then error(result[2], 0) end
      return table.unpack(result, 2, result.n)
    end
    cls.__offlineManualFormationV1 = true
  end
end

-- Reuse pure power calculations only inside one synchronous UI refresh.
do
  local hero = mtHeroData()
  local cls = getmetatable(hero).__index
  if not cls.__offlineSquadsPowerV1 then
    local active
    local function encode(value, depth)
      local kind = type(value)
      if kind == 'nil' or kind == 'number' or kind == 'boolean' or kind == 'string' then
        local text = tostring(value)
        return kind .. #text .. ':' .. text
      end
      if kind ~= 'table' or depth == 0 or getmetatable(value) ~= nil then return nil end
      local parts = {}
      for k,v in pairs(value) do
        local left, right = encode(k, depth-1), encode(v, depth-1)
        if not left or not right then return nil end
        parts[#parts+1] = left .. '=' .. right
      end
      table.sort(parts)
      return '{' .. table.concat(parts, ';') .. '}'
    end
    for _,name in ipairs({'GetHeroPowerByID','GetHeroBasePowerById','GetLordSkillPowerBySkillId'}) do
      local original = cls[name]
      if type(original) == 'function' then
        cls[name] = function(self, ...)
          if not active or self ~= hero then return original(self, ...) end
          local parts = {name}
          for i=1,select('#', ...) do
            local part = encode(select(i, ...), 3)
            if not part then return original(self, ...) end
            parts[#parts+1] = part
          end
          local key = table.concat(parts, '|')
          local result = active[key]
          if not result then
            result = table.pack(original(self, ...))
            active[key] = result
          end
          return table.unpack(result, 1, result.n)
        end
      end
    end
    local form = require('UI/Form_Squads')
    for _,name in ipairs({'OnActive','Squads_SynTeamHero','RefreshTeamPower','OpenTeamPowerTips'}) do
      local original = form[name]
      if type(original) == 'function' then
        form[name] = function(self, ...)
          if active then return original(self, ...) end
          active = {}
          local result = table.pack(pcall(original, self, ...))
          active = nil
          if not result[1] then error(result[2], 0) end
          return table.unpack(result, 2, result.n)
        end
      end
    end
    cls.__offlineSquadsPowerV1 = true
  end
end
