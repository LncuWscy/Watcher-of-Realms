do
  if not rawget(_G,'__WOR_GLOBAL54_CONTENT') then
    local state={version=1,installed=false}
    _G.__WOR_GLOBAL54_CONTENT=state
    local ok,why=pcall(function()
      local root=tostring(CS.UnityEngine.Application.dataPath)..'/../'
      local function data(name)
        local source=tostring(CS.System.IO.File.ReadAllText(root..'_tools/'..name))
        return assert(load(source,name,'t',{}))()
      end
      local resources=data('global54_resources.lua')
      local current=assert(CS.MUF.Resource.ResourceLocationHelper.Instance.Manifest)
      local declared={}
      for _,row in ipairs(resources) do
        assert(not declared[row.key],'Duplicate Global54 resource key')
        declared[row.key]=true
        assert(not row.name:find('..',1,true) and not row.name:find(':',1,true),'Invalid Global54 resource path')
        if row.name:match('%.unity3d$') then
          assert(row.name:sub(1,18)=='OfflineGlobal/v54/','Unisolated Global54 bundle')
          assert(CS.System.IO.File.Exists(root..'Watcher of Realms_Data/StreamingAssets/'..row.name),'Missing Global54 bundle: '..row.name)
        end
        if not row.root then
          assert(not current.m_hashMap:ContainsKey(row.key),'Private Global54 resource key already exists')
        end
      end
      for _,row in ipairs(resources) do
        for _,key in ipairs(row.deps) do assert(declared[key],'Missing Global54 dependency') end
      end
      for _,row in ipairs(resources) do
        if current.m_hashMap:ContainsKey(row.key) then current.m_hashMap[row.key]=row.name
        else current.m_hashMap:Add(row.key,row.name) end
        local deps=CS.System.Array.CreateInstance(typeof(CS.System.Int32),#row.deps)
        for i,key in ipairs(row.deps) do deps[i-1]=key end
        if current.m_assetDeps:ContainsKey(row.key) then current.m_assetDeps[row.key]=deps
        else current.m_assetDeps:Add(row.key,deps) end
      end
      state.resources=#resources
      local localized=data('global54_localization.lua')
      state.originalGetters={}
      state.localizedFields=0
      for name,spec in pairs(localized) do
        local agent=assert(_G['CData_'..name],'Missing CData proxy: '..name)
        local getter=assert(agent[spec.getter],'Missing CData getter: '..name)
        state.originalGetters[name]=getter
        agent[spec.getter]=function(self,...)
          local args={...}
          local cfg=getter(self,...)
          if not cfg or cfg:GetError() then return cfg end
          local keys={}
          for i=1,spec.keys do keys[i]=tostring(args[i]) end
          local row=spec.rows[table.concat(keys,':')]
          if row then
            for field,value in pairs(row) do cfg[field]=value end
          end
          return cfg
        end
        for _,row in pairs(spec.rows) do
          for _ in pairs(row) do state.localizedFields=state.localizedFields+1 end
        end
      end
      local ids={2264,2306,2346,2364,2371}
      state.heroes={}
      for _,id in ipairs(ids) do
        local cfg=CData_Unit:GetValue_ByID(id)
        assert(cfg and not cfg:GetError(),'Missing Global54 hero '..id)
        assert(cfg.m_mName and cfg.m_mName~='' and not cfg.m_mName:match('^%*+$'),'Missing Global54 hero name '..id)
        state.heroes[id]=cfg.m_mName
      end
      state.installed=true
    end)
    if not ok then
      state.error=tostring(why)
      error('Global54 content installation failed: '..state.error)
    end
  end
end
