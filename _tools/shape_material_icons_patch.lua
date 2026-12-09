do
  if not rawget(_G,'__WOR_SHAPE_MATERIAL_ICONS') then
    local state={}
    _G.__WOR_SHAPE_MATERIAL_ICONS=state
    local ok,why=pcall(function()
      local path=tostring(CS.UnityEngine.Application.streamingAssetsPath)
      local incoming=CS.CustomManifest(CS.System.IO.File.ReadAllBytes(path..'/OfflineLogin/manifest.bytes'))
      local current=CS.MUF.Resource.ResourceLocationHelper.Instance.Manifest
      local keys=CS.System.Array.CreateInstance(typeof(CS.System.Int32),incoming.m_hashMap.Count)
      incoming.m_hashMap.Keys:CopyTo(keys,0)
      local queue,seen={},{}
      local function add(key)
        if not seen[key] then seen[key]=true;queue[#queue+1]=key end
      end
      for i=0,keys.Length-1 do
        local key=keys:GetValue(i)
        local name=tostring(incoming.m_hashMap[key])
        if name:find('heroshape_itemicon_',1,true)
          or name:lower()=='shapebox_blue' or name:lower()=='shapebox_red'
          or name:lower()=='item_0251' or name:lower()=='item_0252' then add(key) end
      end
      assert(#queue>0,'Official shape material sprite aliases missing')
      state.sprites=#queue
      local index=1
      while index<=#queue do
        local key=queue[index]
        assert(incoming.m_hashMap:ContainsKey(key),'Missing shape icon dependency')
        local name=tostring(incoming.m_hashMap[key])
        if name:match('%.unity3d$') then
          assert(not name:find('..',1,true) and not name:find(':',1,true),'Invalid resource path')
          assert(CS.System.IO.File.Exists(path..'/'..name),'Missing resource '..name)
        end
        if incoming.m_assetDeps:ContainsKey(key) then
          local deps=incoming.m_assetDeps[key]
          for j=0,deps.Length-1 do add(deps[j]) end
        end
        index=index+1
      end
      local added=0
      for _,key in ipairs(queue) do
        if not current.m_hashMap:ContainsKey(key) then
          current.m_hashMap:Add(key,incoming.m_hashMap[key]);added=added+1
        end
        if incoming.m_assetDeps:ContainsKey(key) then
          local expected=incoming.m_assetDeps[key]
          if not current.m_assetDeps:ContainsKey(key) then
            current.m_assetDeps:Add(key,expected)
          else
            local old=current.m_assetDeps[key]
            local union,have={},{}
            for i=0,old.Length-1 do union[#union+1]=old[i];have[old[i]]=true end
            for i=0,expected.Length-1 do
              if not have[expected[i]] then union[#union+1]=expected[i];have[expected[i]]=true end
            end
            if #union>old.Length then
              local array=CS.System.Array.CreateInstance(typeof(CS.System.Int32),#union)
              for i,value in ipairs(union) do array[i-1]=value end
              current.m_assetDeps[key]=array
            end
          end
        end
      end
      state.added=added
      state.entries=#queue
      state.installed=true
    end)
    if not ok then state.error=tostring(why) end
  end
end
