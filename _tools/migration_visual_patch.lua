do
  if not rawget(_G, '__WOR_MIGRATION_VISUAL') then
    local state = {version=1, movedNpc=0, createdAnchors=0, revealedModels=0}
    _G.__WOR_MIGRATION_VISUAL = state
    local ok,why = pcall(function()
      local U = CS.UnityEngine
      local code = tostring(CS.System.IO.File.ReadAllText(tostring(U.Application.dataPath)..'/../_tools/camp_official_coordinates.lua'))
      local official = assert(load(code,'OfficialCampCoordinates','t',{}))()
      local corrected = {}
      for _,node in ipairs(official.nodes) do corrected[node.path]=true end
      local applied = setmetatable({}, {__mode='k'})
      local function repairCamp(camp)
        if not camp or not camp.m_Scene_Camp or not camp.m_Scene_Camp:Valid() then return end
        local root = camp.m_Scene_Camp.transform
        if root.name~='scene_camp_develop(Clone)' then return end
        if not applied[camp] then
          local function ensure(path)
            local existing = root:Find(path)
            if existing then return existing end
            local parentPath,name = path:match('^(.*)/([^/]+)$')
            local parent = parentPath and ensure(parentPath) or root
            local created = U.GameObject(name or path).transform
            created:SetParent(parent,false)
            state.createdAnchors=state.createdAnchors+1
            return created
          end
          for _,node in ipairs(official.nodes) do
            local t=ensure(node.path)
            t.localPosition=U.Vector3(table.unpack(node.position))
            t.localRotation=U.Quaternion(table.unpack(node.rotation))
            t.localScale=U.Vector3(table.unpack(node.scale))
          end
          applied[camp]=true
          state.coordinatesApplied=true
        end
        for id,cfg in pairs(CData_CampNpc:GetAll()) do
          if type(id)=='number' and corrected['NPC_Root/'..cfg.m_Root] then
            local npc=camp:GetNpc(id)
            local target=camp.m_NpcRoot:Find(cfg.m_Root)
            if npc and target and npc.m_Prefab and npc.m_Prefab:Valid() and npc.m_Prefab.transform.parent~=target then
              -- Missing anchors previously sent these NPCs to Timeline_root.
              npc.m_Prefab.transform:SetParent(target,false)
              npc.m_Transform_Parent=target
              if npc.m_Transform_ParentOld==camp.m_DefaultNpcRoot then npc.m_Transform_ParentOld=nil end
              state.movedNpc=state.movedNpc+1
            end
          end
        end
      end
      state.repairCamp=repairCamp
      local function guarded(fn,...)
        local success,err=pcall(fn,...)
        if not success then state.error=tostring(err) end
      end
      local npcClass=require('UI/Component/Campsites/Npc/CampsiteNpc')
      local init=npcClass.InitEnd
      npcClass.InitEnd=function(self,...)
        guarded(repairCamp,self.m_Campsite)
        return init(self,...)
      end
      local main=require('UI/Form_MainCity')
      local mainActive=main.OnActive
      main.OnActive=function(self,...)
        local result=table.pack(mainActive(self,...))
        guarded(repairCamp,mtCampsiteManager():GetCurrentCampsite())
        return table.unpack(result,1,result.n)
      end
      guarded(repairCamp,mtCampsiteManager():GetCurrentCampsite())

      if DocDefines.STR_NewBagTabName_06==nil then DocDefines.STR_NewBagTabName_06=26206 end
      local bag=require('UI/BackpackIntegration/Form_BackpackIntegration')
      local function repairBag(self)
        for _,key in ipairs({'m_MainTabDataList','m_MainTabDataList_WithOutArtifact'}) do
          for _,row in ipairs(self[key] or {}) do
            if row[1]==6 then row[2]=DocDefines.STR_NewBagTabName_06 end
          end
        end
      end
      local bagActive=bag.OnActive
      bag.OnActive=function(self,...)
        repairBag(self)
        return bagActive(self,...)
      end
      for name,id in pairs(UIDefines) do
        if type(name)=='string' and name:find('BACKPACK') then
          local instance=GetUIInstanceLua(id)
          if instance then repairBag(instance) end
        end
      end
      state.bagLabel=GetCommonText(DocDefines.STR_NewBagTabName_06)

      local hero=require('UI/Form_CharactorMain')
      local function revealHero(self)
        local bg=self.m_BG
        if not bg or not bg.activeSelf or not self.m_SelectHeroData or not self.m_LoadHeroShowFinish or self.m_bShowHeroMovie then return end
        local controller=mtHeroShow().m_HeroModelController
        local model=controller and controller.m_CurHeroModel
        if not model or not model.m_ModelRoot or not model.m_ModelRoot:Valid() then return end
        local image=bg:GetComponent(typeof(U.UI.Image))
        if image and image.sprite and image.sprite.name=='Mask_BK1' then
          bg:SetActive(false)
          state.revealedModels=state.revealedModels+1
        end
      end
      for _,name in ipairs({'_OnHeroLoaded','OnActive','OnUpdate'}) do
        local original=hero[name]
        hero[name]=function(self,...)
          local result=table.pack(original(self,...))
          guarded(revealHero,self)
          return table.unpack(result,1,result.n)
        end
      end
      local instance=GetUIInstanceLua(UIDefines.ID_FORM_CHARACTORMAIN)
      if instance then guarded(revealHero,instance) end
      state.installed=true
    end)
    if not ok then state.error=tostring(why) end
  end
end
do
  local state=rawget(_G,'__WOR_MIGRATION_VISUAL')
  if state and not state.bagCatalog then
    local ok,why=pcall(function()
      local U=CS.UnityEngine
      local bytes=CS.System.IO.File.ReadAllBytes(tostring(U.Application.streamingAssetsPath)..'/OfflineLogin/manifest.bytes')
      local incoming=CS.CustomManifest(bytes)
      local current=CS.MUF.Resource.ResourceLocationHelper.Instance.Manifest
      local keys=CS.System.Array.CreateInstance(typeof(CS.System.Int32),incoming.m_hashMap.Count)
      incoming.m_hashMap.Keys:CopyTo(keys,0)
      local queue,known={},{}
      local function add(key)
        if not known[key] then known[key]=true;queue[#queue+1]=key end
      end
      for i=0,keys.Length-1 do
        local key=keys:GetValue(i)
        local name=tostring(incoming.m_hashMap[key])
        if name:find('BackpackIntegration_left_btn_06',1,true) or name:find('BackpackIntegration_up_fragments_fourgem',1,true)
          or name:find('BackpackIntegration_up_fragments_fivegem',1,true) or name:find('BackpackIntegration_up_fragments_sixgem',1,true) then add(key) end
      end
      local index=1
      while index<=#queue do
        local key=queue[index]
        if incoming.m_assetDeps:ContainsKey(key) then
          local deps=incoming.m_assetDeps[key]
          for i=0,deps.Length-1 do add(deps[i]) end
        end
        index=index+1
      end
      local count=0
      for _,key in ipairs(queue) do
        if not current.m_hashMap:ContainsKey(key) then
          current.m_hashMap:Add(key,incoming.m_hashMap[key])
          if incoming.m_assetDeps:ContainsKey(key) and not current.m_assetDeps:ContainsKey(key) then current.m_assetDeps:Add(key,incoming.m_assetDeps[key]) end
          count=count+1
        end
      end
      state.bagCatalog=true
      state.bagSpriteAliasesAdded=count
      state.version=2
    end)
    if not ok then state.error=tostring(why) end
  end
end
