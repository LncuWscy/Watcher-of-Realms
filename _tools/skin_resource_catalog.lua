do
  local state=assert(rawget(_G,'__WOR_MIGRATION_VISUAL'),'Visual patch must load first')
  if not state.skinCatalog then
    local ok,why=pcall(function()
      local U=CS.UnityEngine
      local base=tostring(U.Application.streamingAssetsPath)..'/'
      local incoming=CS.CustomManifest(CS.System.IO.File.ReadAllBytes(base..'OfflineLogin/manifest.bytes'))
      local current=CS.MUF.Resource.ResourceLocationHelper.Instance.Manifest
      local families={}
      for _,cfg in pairs(CData_Skin:GetAll()) do
        local model=cfg.m_Hmodel
        if type(model)=='string' then
          local family=model:match('^unit_(%d+)_high_show$')
          if family then families[family]=true end
        end
      end
      local keys=CS.System.Array.CreateInstance(typeof(CS.System.Int32),incoming.m_hashMap.Count)
      incoming.m_hashMap.Keys:CopyTo(keys,0)
      local queue,known={},{}
      local available,checking,missing={},{},{}
      local function ready(key)
        if available[key]~=nil then return available[key] end
        if checking[key] then return true end
        if not incoming.m_hashMap:ContainsKey(key) then available[key]=false;return false end
        checking[key]=true
        local name=tostring(incoming.m_hashMap[key])
        local valid=true
        if name:match('%.unity3d$') then
          valid=not name:find('..',1,true) and not name:find(':',1,true) and CS.System.IO.File.Exists(base..name)
          if not valid then missing[name]=true end
        end
        if incoming.m_assetDeps:ContainsKey(key) then
          local deps=incoming.m_assetDeps[key]
          for j=0,deps.Length-1 do if not ready(deps[j]) then valid=false end end
        end
        checking[key]=nil
        available[key]=not not valid
        return available[key]
      end
      local function add(key)
        if not known[key] then known[key]=true;queue[#queue+1]=key end
      end
      for i=0,keys.Length-1 do
        local key=keys:GetValue(i)
        local name=tostring(incoming.m_hashMap[key])
        local family=name:match('unit_(%d+)_') or name:match('HeroHead_(%d+)$')
          or name:match('HeroBust_(%d+)') or name:match('Avatar_icon_(%d+)$')
        if family and families[family] and not current.m_hashMap:ContainsKey(key) and ready(key) then add(key) end
      end
      local index=1
      while index<=#queue do
        local key=queue[index]
        assert(incoming.m_hashMap:ContainsKey(key),'Unknown skin dependency '..tostring(key))
        local name=tostring(incoming.m_hashMap[key])
        if name:match('%.unity3d$') then
          assert(not name:find('..',1,true) and not name:find(':',1,true),'Invalid resource path')
          assert(CS.System.IO.File.Exists(base..name),'Missing skin resource '..name)
        end
        if incoming.m_assetDeps:ContainsKey(key) then
          local deps=incoming.m_assetDeps[key]
          for j=0,deps.Length-1 do add(deps[j]) end
        end
        index=index+1
      end
      local added,edges=0,0
      for _,key in ipairs(queue) do
        if not current.m_hashMap:ContainsKey(key) then
          current.m_hashMap:Add(key,incoming.m_hashMap[key])
          added=added+1
        end
        if not current.m_assetDeps:ContainsKey(key) and incoming.m_assetDeps:ContainsKey(key) then
          current.m_assetDeps:Add(key,incoming.m_assetDeps[key])
          edges=edges+1
        end
      end
      state.skinCatalogEntries=added
      state.skinCatalogDependencies=edges
      state.skinMissingFiles={}
      for name in pairs(missing) do state.skinMissingFiles[#state.skinMissingFiles+1]=name end
      table.sort(state.skinMissingFiles)
      state.skinCatalogError=nil
      state.skinCatalog=true
      state.version=3
    end)
    if not ok then state.skinCatalogError=tostring(why) end
  end
end
