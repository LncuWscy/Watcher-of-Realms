local state = rawget(_G, '__WOR_LOGIN_DYNAMIC') or {}
_G.__WOR_LOGIN_DYNAMIC = state
local prefabName = 'fx_ui_stylize_dlc_loading_spine_pub'

local function registerCatalog()
  if state.catalog then return end
  local root = tostring(CS.UnityEngine.Application.streamingAssetsPath)
  local incoming = CS.CustomManifest(CS.System.IO.File.ReadAllBytes(root .. '/OfflineLogin/manifest.bytes'))
  local current = CS.MUF.Resource.ResourceLocationHelper.Instance.Manifest
  assert(current, 'Original resource catalog is not initialized')
  local keys = CS.System.Array.CreateInstance(typeof(CS.System.Int32), incoming.m_hashMap.Count)
  incoming.m_hashMap.Keys:CopyTo(keys, 0)
  local needed, queue = {}, {}
  local function add(key)
    if not needed[key] then
      needed[key] = true
      queue[#queue+1] = key
    end
  end
  for i=0,keys.Length-1 do
    local key = keys:GetValue(i)
    local path = tostring(incoming.m_hashMap[key])
    if path:find('stylize_dlc_loading', 1, true) or path:find('2026_DLC_KV_loading_bg', 1, true) then add(key) end
  end
  local cursor = 1
  while cursor <= #queue do
    local key = queue[cursor]
    if incoming.m_assetDeps:ContainsKey(key) then
      local deps = incoming.m_assetDeps[key]
      for i=0,deps.Length-1 do add(deps[i]) end
    end
    cursor = cursor+1
  end
  local added = 0
  for _,key in ipairs(queue) do
    if not current.m_hashMap:ContainsKey(key) then
      assert(incoming.m_hashMap:ContainsKey(key), 'Missing native animation dependency')
      current.m_hashMap:Add(key, incoming.m_hashMap[key])
      if incoming.m_assetDeps:ContainsKey(key) then current.m_assetDeps:Add(key, incoming.m_assetDeps[key]) end
      added = added+1
    end
  end
  state.catalog, state.catalogAdded = true, added
end

local function apply(self)
  if not self or not self.m_Effect then return false end
  if state.applied then return true end
  if state.loading then state.form = self; return false end
  registerCatalog()
  state.loading, state.form = true, self
  local function fail(message)
    state.loading = false
    state.error = tostring(message)
  end
  local ok, request = pcall(function()
    return DownloadManager.DownloadFileOnDependWithProgress(
      prefabName, ResourceType.Prefab, function()
        local form = state.form
        if not form or not form.m_Effect then state.loading = false; return end
        local parent = form.m_Effect.transform
        local oldCount = parent.childCount
        local started, err = pcall(function()
          ResourceManager.InstantiateAsync(prefabName, ResourceType.Prefab, function(result)
            state.loading = false
            local applied, applyError = pcall(function()
              assert(result and result.Status == ELoadingStatus.Successed,
                'Native login animation instantiate failed: '..tostring(result and result.Status))
              local object = assert(result.Result, 'Native login animation result is empty')
              assert(parent.childCount > oldCount, 'Native login animation failed to instantiate')
              object.name = 'OfflineNativeLogin'
              object.transform.localPosition = CS.UnityEngine.Vector3.zero
              object.transform.localScale = CS.UnityEngine.Vector3.one
              local graphics = object:GetComponentsInChildren(
                typeof(CS.Spine.Unity.SkeletonGraphic), true)
              assert(graphics.Length == 2, 'Expected both native login skeletons')
              for i=0,graphics.Length-1 do
                graphics[i].raycastTarget = false
                graphics[i].timeScale = 1
              end
              for i=0,oldCount-1 do parent:GetChild(i).gameObject:SetActive(false) end
              form.m_Bg_Image.enabled = false
              state.object, state.applied, state.skeletons, state.error =
                object, true, graphics.Length, nil
            end)
            if not applied then fail(applyError) end
          end, parent)
        end)
        if not started then fail(err) end
      end)
  end)
  if not ok then fail(request); return false end
  return true
end

local function safeApply(self)
  local ok, result = pcall(apply, self)
  if not ok then state.error = tostring(result) end
  return ok and result
end

if not state.hooked then
  local form = require('UI/Form_Login')
  for _,name in ipairs({'_InitEffect', 'OnActive'}) do
    local original = form[name]
    form[name] = function(self, ...)
      local results = table.pack(original(self, ...))
      safeApply(self)
      return table.unpack(results, 1, results.n)
    end
  end
  state.hooked = true
end
safeApply(GetUIInstanceLua(UIDefines.ID_FORM_LOGIN))
return 'native_login_hook='..tostring(state.hooked)..' applied='..tostring(state.applied)..' error='..tostring(state.error)
