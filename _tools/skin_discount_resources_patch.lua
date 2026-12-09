do
  if not rawget(_G,'__WOR_OFFICIAL_SKIN_RESOURCES_V4') then
    local state={}
    _G.__WOR_OFFICIAL_SKIN_RESOURCES=state
    _G.__WOR_OFFICIAL_SKIN_RESOURCES_V2=state
    _G.__WOR_OFFICIAL_SKIN_RESOURCES_V3=state
    _G.__WOR_OFFICIAL_SKIN_RESOURCES_V4=state
    local ok,why=pcall(function()
      local base=tostring(CS.UnityEngine.Application.streamingAssetsPath)..'/'
      local incoming=CS.CustomManifest(CS.System.IO.File.ReadAllBytes(base..'OfflineLogin/manifest.bytes'))
      local current=CS.MUF.Resource.ResourceLocationHelper.Instance.Manifest
      local keys=CS.System.Array.CreateInstance(typeof(CS.System.Int32),incoming.m_hashMap.Count)
      incoming.m_hashMap.Keys:CopyTo(keys,0)
      local queue,seen={},{}
      local models={213211,204812,233511,226611,234411,226311,226711,225911,236411,228911,236311,227511,234711,223412}
      local items={310059,310063,310078,310072,310089,310087,310091,310092,310100,310099,310104,310110,310119,310114}
      local wanted={}
      for _,id in ipairs(models)do
        wanted['HeroBust_'..id]=true
        wanted['Atlas_HeroCard/HeroHead_'..id]=true
        wanted['Atlas_HeroCard_Part/HeroHead_'..id]=true
      end
      for _,id in ipairs(items)do
        wanted['Atlas_Item/Item_'..id]=true;wanted['Atlas_Item_Part/Item_'..id]=true
      end
      for _,id in ipairs({1201,1301,1401,1202,1302,1402,1203,1303,1204,1205,1206,1207,1209,1210})do
        wanted['Atlas_Item/Item_'..id]=true;wanted['Atlas_Item_Part/Item_'..id]=true
      end
      local function add(key)
        if not seen[key] then seen[key]=true;queue[#queue+1]=key end
      end
      for i=0,keys.Length-1 do
        local key=keys:GetValue(i)
        local name=tostring(incoming.m_hashMap[key])
        if name:find('ActSkindiscount',1,true) or name:find('CallingStone_skin_img_',1,true) or wanted[name] then add(key) end
      end
      local index=1
      while index<=#queue do
        local key=queue[index]
        assert(incoming.m_hashMap:ContainsKey(key),'Unknown discount-page dependency')
        local name=tostring(incoming.m_hashMap[key])
        if name:match('%.unity3d$') then
          assert(not name:find('..',1,true) and not name:find(':',1,true),'Invalid discount resource path')
          assert(CS.System.IO.File.Exists(base..name),'Missing discount resource '..name)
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
          current.m_hashMap:Add(key,incoming.m_hashMap[key]);added=added+1
        end
        if incoming.m_assetDeps:ContainsKey(key) then
          local expected=incoming.m_assetDeps[key]
          if not current.m_assetDeps:ContainsKey(key) then
            current.m_assetDeps:Add(key,expected);edges=edges+1
          else
            local old=current.m_assetDeps[key]
            local union,known={},{}
            for j=0,old.Length-1 do union[#union+1]=old[j];known[old[j]]=true end
            for j=0,expected.Length-1 do if not known[expected[j]]then
              union[#union+1]=expected[j];known[expected[j]]=true
            end end
            if #union>old.Length then
              local array=CS.System.Array.CreateInstance(typeof(CS.System.Int32),#union)
              for j,value in ipairs(union)do array[j-1]=value end
              current.m_assetDeps[key]=array;edges=edges+1
            end
          end
        end
      end
      state.entries=added;state.dependencies=edges;state.checked=#queue;state.installed=true
    end)
    if not ok then state.error=tostring(why) end
  end
end
