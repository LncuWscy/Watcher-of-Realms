do
  if not rawget(_G, '__WOR_CAMP_SHORTCUT_SHELF') then
    local state = {version = 9, shelfFixes = 0}
    _G.__WOR_CAMP_SHORTCUT_SHELF = state
    local ok, err = pcall(function()
      local U = CS.UnityEngine
      local function fixShelf(npc)
        if not npc or tonumber(npc.m_NpcId) ~= 1001009 or
           not npc.m_Prefab or not npc.m_Prefab:Valid() then return end
        local go = npc.m_Prefab
        local meshes = go:GetComponentsInChildren(typeof(U.MeshFilter), true)
        for i = 0, meshes.Length - 1 do
          local mesh = meshes[i]
          local t = mesh.transform
          if mesh.sharedMesh and mesh.sharedMesh.name == 'scene_cd_dwarshop' and
             t.parent == go.transform then
            -- This bundle's wrapper retains the scene placement on its child.
            -- Camp already applies that placement through Dwarfshop_root.
            if t.localPosition.sqrMagnitude > 0.001 or
               U.Quaternion.Angle(t.localRotation, U.Quaternion.identity) > 0.01 then
              t.localPosition = U.Vector3.zero
              t.localRotation = U.Quaternion.identity
              state.shelfFixes = state.shelfFixes + 1
            end
          end
        end
      end
      state.fixShelf = fixShelf

      local function update(form)
        if CS.DataExchanger.Instance:IsInBattle() then return end
        local mgr = mtCampsiteManager()
        local camp = mgr:GetCurrentCampsite()
        if camp then
          fixShelf(camp:GetNpc(1001009))
        end
        if not form or not form:IsActive() then return end
        local go = form.m_OfflineBossBookShortcut
        if go and go:Valid() then
          go:SetActive(false)
          U.Object.Destroy(go)
          form.m_OfflineBossBookShortcut = nil
        end
      end
      state.update = update

      local initEnd = assert(npcClass.InitEnd)
      npcClass.InitEnd = function(self, ...)
        local result = table.pack(initEnd(self, ...))
        fixShelf(self)
        return table.unpack(result, 1, result.n)
      end
      local formClass = require('UI/Form_MainCity')
      for _, name in ipairs({'AfterInit', 'OnActive'}) do
        local original = assert(formClass[name])
        formClass[name] = function(self, ...)
          local result = table.pack(original(self, ...))
          local worked, why = pcall(update, self)
          if not worked then state.error = tostring(why) end
          return table.unpack(result, 1, result.n)
        end
      end
      local originalUpdate = assert(formClass.OnUpdate)
      formClass.OnUpdate = function(self, ...)
        local result = table.pack(originalUpdate(self, ...))
        local now = U.Time.realtimeSinceStartup
        if self:IsActive() and now - (self.m_OfflineBossBookLastCheck or -10) >= 1 then
          self.m_OfflineBossBookLastCheck = now
          local worked, why = pcall(update, self)
          if not worked then state.error = tostring(why) end
        end
        return table.unpack(result, 1, result.n)
      end
      state.installed = true
    end)
    if not ok then state.error = tostring(err) end
  end
end
