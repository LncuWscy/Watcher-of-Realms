do
  local state=assert(rawget(_G,'__WOR_MIGRATION_VISUAL'),'Visual patch must load first')
  if not state.contentCatalog or state.contentCatalogRevision~=4 then
    local ok,why=pcall(function()
      local U=CS.UnityEngine
      local root=tostring(U.Application.dataPath)..'/../'
      local source=tostring(CS.System.IO.File.ReadAllText(root..'_tools/migration_content_catalog_data.lua'))
      local data=assert(load(source,'MigrationContentCatalogData','t',{}))()
      local incoming=CS.CustomManifest(CS.System.IO.File.ReadAllBytes(tostring(U.Application.streamingAssetsPath)..'/OfflineLogin/manifest.bytes'))
      local current=CS.MUF.Resource.ResourceLocationHelper.Instance.Manifest
      local declared={}
      for _,entry in ipairs(data.entries) do
        assert(not declared[entry.key],'Duplicate catalog key')
        declared[entry.key]=true
      end
      for _,entry in ipairs(data.entries) do
        assert(incoming.m_hashMap:ContainsKey(entry.key),'Missing official catalog key')
        assert(tostring(incoming.m_hashMap[entry.key])==entry.name,'Official catalog entry changed')
        if entry.name:match('%.unity3d$') then
          assert(not entry.name:find('..',1,true) and not entry.name:find(':',1,true),'Invalid resource path')
          assert(CS.System.IO.File.Exists(tostring(U.Application.streamingAssetsPath)..'/'..entry.name),'Missing resource '..entry.name)
        end
        if incoming.m_assetDeps:ContainsKey(entry.key) then
          local deps=incoming.m_assetDeps[entry.key]
          for i=0,deps.Length-1 do
            assert(declared[deps[i]],'Incomplete resource dependency graph')
          end
        end
      end
      local dependencyUpdates={}
      local augmented,augmentedEdges=0,0
      for _,entry in ipairs(data.entries) do
        local key=entry.key
        if current.m_assetDeps:ContainsKey(key) and incoming.m_assetDeps:ContainsKey(key) then
          local old=current.m_assetDeps[key]
          local expected=incoming.m_assetDeps[key]
          local union,seen={},{}
          for i=0,old.Length-1 do
            union[#union+1]=old[i];seen[old[i]]=true
          end
          local missing=0
          for i=0,expected.Length-1 do
            local dep=expected[i]
            if not seen[dep] then
              union[#union+1]=dep;seen[dep]=true;missing=missing+1
            end
          end
          if missing>0 then
            local array=CS.System.Array.CreateInstance(typeof(CS.System.Int32),#union)
            for i,value in ipairs(union) do array[i-1]=value end
            dependencyUpdates[#dependencyUpdates+1]={key=key,value=array}
            augmented=augmented+1;augmentedEdges=augmentedEdges+missing
          end
        end
      end
      local added,edges=0,0
      for _,entry in ipairs(data.entries) do
        local key=entry.key
        if not current.m_hashMap:ContainsKey(key) then
          current.m_hashMap:Add(key,entry.name)
          added=added+1
        end
        if not current.m_assetDeps:ContainsKey(key) and incoming.m_assetDeps:ContainsKey(key) then
          current.m_assetDeps:Add(key,incoming.m_assetDeps[key])
          edges=edges+1
        end
      end
      for _,update in ipairs(dependencyUpdates) do current.m_assetDeps[update.key]=update.value end
      state.contentCatalog=true
      state.contentCatalogRevision=4
      state.contentCatalogEntries=(state.contentCatalogEntries or 0)+added
      state.contentCatalogDependencies=(state.contentCatalogDependencies or 0)+edges
      state.contentCatalogAugmentedRecords=(state.contentCatalogAugmentedRecords or 0)+augmented
      state.contentCatalogAugmentedEdges=(state.contentCatalogAugmentedEdges or 0)+augmentedEdges
      state.contentCatalogError=nil
      state.version=5
    end)
    if not ok then state.contentCatalogError=tostring(why) end
  end
end
