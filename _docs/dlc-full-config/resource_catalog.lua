return function(data,globals)
  globals=globals or _G
  local cs=globals.CS
  local assets=tostring(cs.UnityEngine.Application.streamingAssetsPath)
  local incoming=cs.CustomManifest(cs.System.IO.File.ReadAllBytes(assets..'/OfflineLogin/manifest.bytes'))
  local current=cs.MUF.Resource.ResourceLocationHelper.Instance.Manifest
  local selected,changes={},{}
  for _,entry in ipairs(data.entries) do
    assert(not selected[entry.key],'Duplicate DLC resource key')
    selected[entry.key]=entry
  end
  for _,entry in ipairs(data.entries) do
    local key=entry.key
    assert(incoming.m_hashMap:ContainsKey(key) and tostring(incoming.m_hashMap[key])==entry.name,
      'Official DLC resource changed: '..entry.name)
    if entry.name:match('%.unity3d$') then
      assert(not entry.name:find('..',1,true) and not entry.name:find(':',1,true),'Invalid DLC resource path')
      assert(cs.System.IO.File.Exists(assets..'/'..entry.name),'Missing DLC asset '..entry.name)
    end
    if current.m_hashMap:ContainsKey(key) then
      assert(tostring(current.m_hashMap[key])==entry.name,'DLC resource collides with a legacy alias: '..entry.name)
    else changes[#changes+1]={dictionary=current.m_hashMap,key=key,value=entry.name} end
    if incoming.m_assetDeps:ContainsKey(key) then
      local deps=incoming.m_assetDeps[key]
      local old=current.m_assetDeps:ContainsKey(key) and current.m_assetDeps[key]
      local union,seen={},{}
      if old then for i=0,old.Length-1 do union[#union+1]=old[i];seen[old[i]]=true end end
      local missing=0
      for i=0,deps.Length-1 do
        local dep=deps[i]
        assert(selected[dep],'Incomplete DLC resource graph')
        if not seen[dep] then union[#union+1]=dep;seen[dep]=true;missing=missing+1 end
      end
      if not old or missing>0 then
        local value=cs.System.Array.CreateInstance(globals.typeof(cs.System.Int32),#union)
        for i,id in ipairs(union) do value[i-1]=id end
        changes[#changes+1]={dictionary=current.m_assetDeps,key=key,value=value,old=old}
      end
    end
  end
  return function(undo)
    for _,entry in ipairs(changes) do
      local dict,key,old=entry.dictionary,entry.key,entry.old
      if old then dict[key]=entry.value else dict:Add(key,entry.value) end
      undo[#undo+1]=function()if old then dict[key]=old else dict:Remove(key)end end
    end
    return #changes
  end
end
