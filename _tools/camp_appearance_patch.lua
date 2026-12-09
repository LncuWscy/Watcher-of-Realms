do
  if not rawget(_G, '__WOR_CAMP_APPEARANCE') then
    local state = {version = 2, remappedBindings = 0, normalizedShelves = 0}
    _G.__WOR_CAMP_APPEARANCE = state
    local ok, why = pcall(function()
      local U = CS.UnityEngine
      local npcClass = require('UI/Component/Campsites/Npc/CampsiteNpc')
      local normalized = setmetatable({}, {__mode = 'k'})
      local function normalizeShelf(go, resource)
        if not go or not go:Valid() or normalized[go] or
           (resource ~= 'scene_cd_dwarshop_sksc' and resource ~= 'scene_cd_dwarshop_es') then return end
        local root = go.transform
        local offset
        for i = 0, root.childCount - 1 do
          local child = root:GetChild(i)
          if child:GetComponent(typeof(U.MeshFilter)) then
            offset = child.localPosition
            break
          end
        end
        -- These exported prefabs retain a scene-space translation on every
        -- child. Keep imported mesh rotations and relative VFX placement.
        local parent = root.parent
        if offset and offset.sqrMagnitude > 25 and parent and parent.position.sqrMagnitude > 25 then
          for i = 0, root.childCount - 1 do
            local child = root:GetChild(i)
            child.localPosition = child.localPosition - offset
          end
          state.normalizedShelves = state.normalizedShelves + 1
        end
        normalized[go] = true
      end
      state.normalizeShelf = normalizeShelf
      local safeLoad = assert(npcClass._SafeLoad)
      npcClass._SafeLoad = function(self, resource, parent, callback, ...)
        if tonumber(self.m_NpcId) == 1001009 and type(callback) == 'function' then
          local originalCallback = callback
          callback = function(go, ...)
            normalizeShelf(go, resource)
            return originalCallback(go, ...)
          end
        end
        return safeLoad(self, resource, parent, callback, ...)
      end
      local parse = assert(npcClass.ParseAndSetForceShow)
      npcClass.ParseAndSetForceShow = function(self, binding, ...)
        local camp = self.m_Campsite
        if tonumber(self.m_NpcId) == 20114 and type(binding) == 'string' and camp and
           not camp:GetNpc(6100030) and camp:GetNpc(1001009) then
          -- Backported skin rows refer to the new client's shelf NPC ID.
          local entries = {}
          for entry in (binding .. ';'):gmatch('(.-);') do
            local id, model = entry:match('^%s*(%d+)%s*,%s*(.-)%s*$')
            if tonumber(id) == 6100030 then
              entry = '1001009,' .. model
              state.remappedBindings = state.remappedBindings + 1
            end
            entries[#entries + 1] = entry
          end
          binding = table.concat(entries, ';')
        end
        return parse(self, binding, ...)
      end
      state.refreshShelf = function(camp)
        local npc = camp and camp:GetNpc(20114)
        if not npc or not npc.m_CurrentSkinCfg then return end
        npc:ParseAndSetForceHide(npc.m_BindNpcMap)
        npc:ParseAndSetForceShow(npc.m_CurrentSkinCfg.m_BindNPC)
        local shelf = camp:GetNpc(1001009)
        if shelf then normalizeShelf(shelf.m_ForceShowPrefab, shelf.m_ForceShowEnabled) end
      end

      local path = tostring(U.Application.dataPath) .. '/../_tools/camp_appearance_settings.lua'
      local source = tostring(CS.System.IO.File.ReadAllText(path))
      local settings = assert(load(source, 'CampAppearanceSettings', 't', {}))()
      local theme = settings.theme
      if theme ~= nil then
        assert(CampsitePretendConfigName[theme], 'Unknown native campsite theme')
        assert(require(CampsitePretendConfigName[theme]), 'Missing native campsite theme')
        local managerClass = require('UI/Component/Campsites/CampsiteManager')
        local selectTheme = assert(managerClass.GetCurrentCampsitePretend)
        managerClass.GetCurrentCampsitePretend = function(self, refresh)
          -- This is a local appearance preference, not an activity/unlock grant.
          self.m_CurrentCampsitePretend = state.theme
          return state.theme
        end
        state.originalSelectTheme = selectTheme
        state.theme = theme
      end
      state.installed = true
      state.refreshShelf(mtCampsiteManager():GetCurrentCampsite())
    end)
    if not ok then state.error = tostring(why) end
  end
end
