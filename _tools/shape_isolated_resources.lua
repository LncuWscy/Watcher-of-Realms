return function()
  if rawget(_G,'__WOR_SHAPE_ISOLATED') then return __WOR_SHAPE_ISOLATED end
  local root=tostring(CS.UnityEngine.Application.dataPath)..'/../'
  local path=root..'_docs/dlc-full-config/shape-display/isolated-plan.lua'
  local bytes=tostring(CS.System.IO.File.ReadAllText(path))
  local plan=assert(load(bytes,'IsolatedShapeResources','t',{}))()
  local manifest=assert(CS.MUF.Resource.ResourceLocationHelper.Instance.Manifest)
  local added,aliases={},{}
  for _,row in ipairs(plan) do
    assert(type(row.key)=='number' and type(row.name)=='string' and type(row.deps)=='table')
    if row.root then
      assert(row.name:match('^unit_%d+_%d'), 'Unexpected shape asset alias')
      assert(not manifest.m_hashMap:ContainsKey(row.key) or tostring(manifest.m_hashMap[row.key])==row.name,
        'Shape alias conflicts with the active catalog')
      aliases[#aliases+1]=row
    else
      assert(row.name:sub(1,16)=='OfflineShape/v1/' and not row.name:find('..',1,true),
        'Invalid isolated shape resource path')
      assert(not manifest.m_hashMap:ContainsKey(row.key),'Isolated shape resource ID collision')
      assert(CS.System.IO.File.Exists(root..'Watcher of Realms_Data/StreamingAssets/'..row.name),
        'Missing isolated shape bundle: '..row.name)
      added[row.key]=row
    end
  end
  for _,row in ipairs(plan) do
    for _,dependency in ipairs(row.deps) do assert(added[dependency],'Unisolated shape dependency') end
  end
  for key,row in pairs(added) do manifest.m_hashMap:Add(key,row.name) end
  for _,row in ipairs(aliases) do
    if not manifest.m_hashMap:ContainsKey(row.key) then manifest.m_hashMap:Add(row.key,row.name) end
  end
  for _,row in ipairs(plan) do
    local deps=CS.System.Array.CreateInstance(typeof(CS.System.Int32),#row.deps)
    for i,key in ipairs(row.deps) do deps[i-1]=key end
    if manifest.m_assetDeps:ContainsKey(row.key) then manifest.m_assetDeps[row.key]=deps
    elseif #row.deps>0 then manifest.m_assetDeps:Add(row.key,deps) end
  end
  local result={version=1,bundles=#plan-#aliases,aliases=#aliases,installed=true}
  _G.__WOR_SHAPE_ISOLATED=result
  return result
end
