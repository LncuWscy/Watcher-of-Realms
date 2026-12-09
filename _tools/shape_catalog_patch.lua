do
  if not rawget(_G, '__WOR_SHAPE_CATALOG') then
    local state = {version=1, installed=false}
    _G.__WOR_SHAPE_CATALOG = state
    local ok, why = pcall(function()
      local U = CS.UnityEngine
      local base = tostring(U.Application.streamingAssetsPath) .. '/'
      local incoming = CS.CustomManifest(CS.System.IO.File.ReadAllBytes(
        base .. 'OfflineLogin/manifest.bytes'))
      local current = CS.MUF.Resource.ResourceLocationHelper.Instance.Manifest
      assert(current, 'resource manifest is not initialized')

      local shapeIds = {
        20041,20042,20191,20192,20341,20342,20421,20422,20481,20482,
        20581,20582,20851,20852,21711,21712,21801,21802,21831,21832,
        21881,21882,22001,22002,22011,22012,22051,22052,22111,22112,
        22121,22122,22181,22182,22201,22202,22301,22302,22821,22822,
        22901,23201,23202
      }
      local heroIds = {
        2004,2019,2034,2042,2048,2058,2085,2171,2180,2183,2188,
        2200,2201,2205,2211,2212,2218,2220,2230,2282,2290,2320
      }
      local function hasPrefix(name, prefix)
        return name:find(prefix, 1, true) ~= nil
      end
      local function isShapeResource(name)
        local lower = name:lower()
        if lower:find('heroshape', 1, true)
          or lower:find('charactor_shape_', 1, true) then
          return true
        end
        for _, id in ipairs(shapeIds) do
          if hasPrefix(lower, 'unit_' .. tostring(id))
            or hasPrefix(lower, 'hero' .. tostring(id))
            or hasPrefix(lower, 'herobust_' .. tostring(id))
            or lower:find('unit_' .. tostring(id), 1, true)
            or lower:find('hero' .. tostring(id), 1, true) then
            return true
          end
        end
        for _, id in ipairs(heroIds) do
          if lower:find('unit_' .. tostring(id) .. '_', 1, true)
            and (lower:find('_high_show', 1, true)
              or lower:find('_low_h', 1, true)
              or lower:find('_spine', 1, true)
              or lower:find('characters_unit_', 1, true)
              or lower:find('charactors', 1, true)) then
            return true
          end
        end
        return false
      end

      local keys = CS.System.Array.CreateInstance(typeof(CS.System.Int32),
                                                   incoming.m_hashMap.Count)
      incoming.m_hashMap.Keys:CopyTo(keys, 0)
      local queue, seen = {}, {}
      local function add(key)
        if not seen[key] then seen[key] = true; queue[#queue+1] = key end
      end
      for i=0,keys.Length-1 do
        local key = keys:GetValue(i)
        local name = tostring(incoming.m_hashMap[key])
        if isShapeResource(name) then add(key) end
      end
      local index = 1
      while index <= #queue do
        local key = queue[index]
        if incoming.m_assetDeps:ContainsKey(key) then
          local deps = incoming.m_assetDeps[key]
          for j=0,deps.Length-1 do add(deps[j]) end
        end
        index = index + 1
      end
      local added, edges = 0, 0
      for _, key in ipairs(queue) do
        local name = tostring(incoming.m_hashMap[key])
        if name:match('%.unity3d$') then
          assert(not name:find('..', 1, true) and not name:find(':', 1, true),
                 'invalid shape resource path')
          assert(CS.System.IO.File.Exists(base .. name),
                 'missing shape resource ' .. name)
        end
        if not current.m_hashMap:ContainsKey(key) then
          current.m_hashMap:Add(key, incoming.m_hashMap[key])
          added = added + 1
        end
        if incoming.m_assetDeps:ContainsKey(key)
          and not current.m_assetDeps:ContainsKey(key) then
          current.m_assetDeps:Add(key, incoming.m_assetDeps[key])
          edges = edges + 1
        end
      end
      state.entries = #queue
      state.added = added
      state.edges = edges
      local path=tostring(U.Application.dataPath)..'/../_tools/shape_isolated_resources.lua'
      local source=tostring(CS.System.IO.File.ReadAllText(path))
      state.isolated=assert(load(source,'IsolatedShapeResourceLoader','t',_G))()()
      state.installed = true
    end)
    if not ok then state.error = tostring(why) end
  end
end
