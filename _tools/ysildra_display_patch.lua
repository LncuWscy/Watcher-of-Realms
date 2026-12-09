do
  local previous=rawget(_G,'__WOR_YSILDRA_DISPLAY')
  if not previous or (tonumber(previous.version) or 0)<49
    or previous.installed~=true then
    local state={version=49,disabledParticleNames={},fxDiagnosticNames={},fxDiagnostics={},textureBundles={},textureErrors={},battleShaderCollections={}}
    _G.__WOR_YSILDRA_DISPLAY=state
    local ok,why=pcall(function()
      local path=tostring(CS.UnityEngine.Application.streamingAssetsPath)
      local incoming=CS.CustomManifest(CS.System.IO.File.ReadAllBytes(path..'/OfflineLogin/manifest.bytes'))
      local current=CS.MUF.Resource.ResourceLocationHelper.Instance.Manifest
      local keys=CS.System.Array.CreateInstance(typeof(CS.System.Int32),incoming.m_hashMap.Count)
      incoming.m_hashMap.Keys:CopyTo(keys,0)
      local queue,seen,aliases,bannerAliases={},{},{},{}
      local ingridBannerQueue,ingridBannerSeen={},{}
      local roots={hero=0,banner=0,battleFx=0,teamAttackFx=0,languageCN=0,languageEN=0}
      local function add(key)
        if not seen[key] then seen[key]=true;queue[#queue+1]=key end
      end
      local function addIngridBanner(key)
        add(key)
        if not ingridBannerSeen[key] then
          ingridBannerSeen[key]=true
          ingridBannerQueue[#ingridBannerQueue+1]=key
        end
      end
      for i=0,keys.Length-1 do
        local key=keys:GetValue(i)
        local name=tostring(incoming.m_hashMap[key])
        if name=='Panel_LotteryFaction_LimitUp_NeZha_03'
          or name=='fx_ui_Panel_LotteryFaction_LimitUp_NeZha_03_fenwei'
          or name:match('^fx_ui_Panel_LotteryFaction_LimitUp_NeZha_03_fenwei_zzp%d+$') then
          bannerAliases[#bannerAliases+1]=name;add(key)
        end
        -- Serenity (49055) banner: ResourceManager resolves the prefab by its
        -- asset alias, not by the bundle path. Without these alias rows the
        -- instantiate callback never fires and the summon page stays black.
        if name=='Panel_LotteryFaction_LimitUp_Lord_Ingrid_02'
          or name:match('^card_bg_23692266')
          or name:match('^fx_ui_Panel_LotteryFaction_LimitUp_Lord_Ingrid_02fenwei') then
          add(key)
        end
        -- Skill animation events resolve these aliases separately from the
        -- hero bundle path; explicitly migrate every official skill prefab
        -- and its dependency closure for the new base and skin.
        if name:match('^unit_2347') or name:match('^unit_2369') or name:match('^unit_2292')
          or name:match('^unit_60321') or name:match('^fx_scene_cd_ls_wenli')
          or name:match('^unit_2034_1_') or name:match('^unit_2320_[12]_')
          or name=='hero_2369' or name:match('^fx_ui_2369_')
          or name=='Battle_BuffLayerNode_2369'
          or name:match('^Atlas_Battle[^/]*/battle_blood_2369') then
          roots.teamAttackFx=roots.teamAttackFx+1;add(key)
        end
        if name:match('^Atlas_Skill[^/]*/skill_2347[0-3]$')
          or name:match('^Atlas_Skill[^/]*/skill_2369[0-3]$')
          or name:match('^Atlas_HeroCard[^/]*/HeroHead_2347$')
          or name:match('^Atlas_HeroCard[^/]*/HeroHead_2369$')
          or name=='Atlas_HeroSkillCard/Avatar_icon_2347'
          or name=='Atlas_HeroSkillCard/Avatar_icon_2369' then
          aliases[#aliases+1]=key;add(key)
        end
        if name:match('%.unity3d$') then
          if name:find('2347',1,true) or name:find('2369',1,true) or name:find('2292',1,true) then
            roots.hero=roots.hero+1;add(key)
          elseif name:find('60321',1,true) or name:match('^Art/fx_scene_cd_ls_wenli%d?%.unity3d$') then
            roots.battleFx=roots.battleFx+1;add(key)
          elseif name=='AutoGen/Mix/Effects/Charactors/war_unit_2034_add.unity3d'
            or name=='AutoGen/Mix/Effects/Charactors/war_unit_2320_add.unity3d' then
            roots.teamAttackFx=roots.teamAttackFx+1;add(key)
          elseif name:find('Panel_LotteryFaction_LimitUp_FirstNew',1,true)
            or name:find('Panel_LotteryFaction_LimitUp_Lord_Cassiel',1,true)
            or name:find('Panel_LotteryFaction_LimitUp_NeZha_03',1,true)
            or name:find('Panel_LotteryFaction_LimitUp_Lord_Ingrid_02',1,true)
            or name:find('fx_ui_LotteryFaction_LimitUp_Lord_Ingrid_02',1,true)
            or name:find('card_bg_23692266',1,true)
            or name:find('fx_ui_FirstNew_ziti',1,true) then
            roots.banner=roots.banner+1;add(key)
          end
          if name=='UI/Panel_LotteryFaction_LimitUp_Lord_Ingrid_02.unity3d'
            or name=='Art/fx_ui_Panel_LotteryFaction_LimitUp_Lord_Ingrid_02fenwei.unity3d'
            or name=='UI/card_bg_23692266.unity3d'
            or name=='UI/card_bg_23692266_1.unity3d'
            or name=='UI/card_bg_23692266_2.unity3d'
            or name=='UI/Panel_LotteryFaction_LimitUp_Lord_effect.unity3d' then
            addIngridBanner(key)
          end
        end
      end
      local languageBundles={
        CN_0='Document/ExLanguageCN_0.unity3d',
        EN_0='Document/ExLanguageEN_0.unity3d',
      }
      for suffix,name in pairs(languageBundles) do
        if CS.System.IO.File.Exists(path..'/'..name) then
          if suffix=='CN_0' then roots.languageCN=1 else roots.languageEN=1 end
        end
      end
      assert(#aliases>=13,'Incomplete official hero sprite aliases')
      assert(roots.hero>0,'Missing official Ysildra/Nezha hero bundles')
      assert(roots.banner>0,'Missing official first-appearance summon artwork')
      assert(roots.battleFx>=3,'Missing official winter/60321 battle FX bundles')
      assert(roots.teamAttackFx>=50,'Missing official deployed-hero attack FX aliases')
      assert(#bannerAliases==5,'Incomplete official summon banner and effect aliases')
      assert(roots.languageCN>0,'Missing official Simplified Chinese hero localization')
      local index=1
      while index<=#queue do
        local key=queue[index]
        assert(incoming.m_hashMap:ContainsKey(key),'Missing official sprite dependency')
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
      local bannerIndex=1
      while bannerIndex<=#ingridBannerQueue do
        local key=ingridBannerQueue[bannerIndex]
        if incoming.m_assetDeps:ContainsKey(key) then
          local deps=incoming.m_assetDeps[key]
          for i=0,deps.Length-1 do addIngridBanner(deps[i]) end
        end
        bannerIndex=bannerIndex+1
      end
      local added,replaced=0,0
      for _,key in ipairs(queue) do
        local incomingName=incoming.m_hashMap[key]
        if current.m_hashMap:ContainsKey(key) then
          if tostring(current.m_hashMap[key])~=tostring(incomingName) then
            current.m_hashMap[key]=incomingName;replaced=replaced+1
          end
        else
          current.m_hashMap:Add(key,incomingName);added=added+1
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
      local loadedLanguages={}
      if roots.languageCN>0 then loadedLanguages.CN_0='available' end
      if roots.languageEN>0 then loadedLanguages.EN_0='available' end
      state.languageBundles=roots.languageCN+roots.languageEN
      state.loadedLanguages=loadedLanguages
      -- Let the native dependency downloader load the bundle closure. Direct
      -- AssetBundle.LoadFromFile here races the downloader and can load the
      -- same shared Atlas_HeroCard bundle twice during startup.
      local preloadOk,preloadResult=pcall(function()
        return DownloadManager.DownloadFileOnDepends(
          {'Panel_LotteryFaction_LimitUp_Lord_Ingrid_02'},ResourceType.UI)
      end)
      state.ingridBannerPreload=preloadOk
      if not preloadOk then state.ingridBannerPreloadError=tostring(preloadResult) end
      state.ingridBannerBundleCount=0
      state.ingridBannerBundleErrors={}
      state.heroBundles=roots.hero
      state.bannerBundles=roots.banner
      -- Add only the official shader variants referenced by Ysildra's battle FX.
      local okWarm,warmError=pcall(function()
        local bundles=CS.UnityEngine.AssetBundle.GetAllLoadedAssetBundles()
        local shaderBundle
        for i=0,bundles.Length-1 do
          local bundle=bundles[i]
          if tostring(bundle.name):lower()=='art/shadervariants.unity3d' then
            shaderBundle=bundle;break
          end
        end
        assert(shaderBundle,'Legacy ShaderVariants bundle is not loaded')
        local svcList=shaderBundle:LoadAsset('assets/shaders/svclist.asset',typeof(CS.SVCList))
        assert(svcList and svcList.list,'Legacy SVCList asset unavailable')
        local normal=CS.UnityEngine.Rendering.PassType.Normal
        local forward=CS.UnityEngine.Rendering.PassType.ForwardBase
        local configurations={
          {collection='66696d',shader='zgameeffect/dissolve_noise_mask_common',pass=normal,expectedAdded=32,keywords={}},
          {collection='ce13bd',shader='zgameeffect/dissolve_noise_mask_vertexoffset_common',pass=normal,expectedAdded=32,keywords={}},
          {collection='a3c33a',shader='zgameeffect/dissolve_ase new2',pass=forward,
            expectedAdded=3,keywords={{},{'INSTANCING_ON'},{'INSTANCING_ON','_NOISE_ON_ON'}}},
          {collection='43b97c',shader='<effect>_ml/blendeduv_ml',pass=normal,expectedAdded=1,keywords={{}}},
          {collection='232e71',shader='<effect>_ml/mobilealphaaddztestoff_ml',pass=normal,expectedAdded=1,keywords={{}}},
          {collection='700755',shader='<effect>_ml/additive_ml',pass=normal,expectedAdded=1,keywords={{}}},
          {collection='830fd1',shader='zgameeffect/dissolve_ase new mist',pass=normal,
            expectedAdded=2,keywords={{},{'_ALPHA_ON_ON'}}},
          {collection='054f64',shader='zgameeffect/distortionuvmask',pass=forward,
            expectedAdded=2,keywords={{'DIRECTIONAL'},{'DIRECTIONAL','LIGHTPROBE_SH'}}},
        }
        local totalBefore,totalAfter,totalAdded=0,0,0
        for _,config in ipairs(configurations) do
          local collection
          for i=0,svcList.list.Length-1 do
            local item=svcList.list[i]
            if item and tostring(item.name)==config.collection then collection=item;break end
          end
          assert(collection,'Legacy SVC '..config.collection..' missing')
          local shader=shaderBundle:LoadAsset(config.shader,typeof(CS.UnityEngine.Shader))
          assert(shader,'Legacy shader unavailable: '..config.shader)
          local before=tonumber(collection.variantCount) or 0
          local added=0
          local variants=config.keywords
          if config.collection=='66696d' or config.collection=='ce13bd' then
            variants={}
            local flags={'ENABLE_MAINTEX','ENABLE_DISSOLVE','ENABLE_NOISE','ENABLE_MASK'}
            for rotate=0,1 do
              for mask=0,15 do
                local words={}
                if config.collection=='66696d' and rotate==1 then words[#words+1]='_ROTATE_ON' end
                if config.collection=='ce13bd' and rotate==1 then words[#words+1]='ENABLE_VERTEX_OFFSET' end
                for bit=1,4 do
                  if math.floor(mask/2^(bit-1))%2==1 then words[#words+1]=flags[bit] end
                end
                variants[#variants+1]=words
              end
            end
          end
          for _,keywords in ipairs(variants) do
            local okAdd,result=pcall(function()
              return collection:Add({shader=shader,passType=config.pass,keywords=keywords})
            end)
            assert(okAdd,'Unable to add official '..config.collection..' shader variant: '..tostring(result))
            if result then added=added+1 end
          end
          collection:WarmUp()
          local after=tonumber(collection.variantCount) or 0
          assert(added>=config.expectedAdded,'Official shader variants were not added: '..config.collection)
          assert(after>=before+config.expectedAdded,'Official shader variant count is short: '..config.collection)
          assert(collection.isWarmedUp==true,'Shader collection did not warm up: '..config.collection)
          totalBefore=totalBefore+before;totalAfter=totalAfter+after;totalAdded=totalAdded+added
          state.battleShaderCollections[config.collection]={before=before,after=after,added=added,warm=true}
        end
        local primary=state.battleShaderCollections['054f64']
        state.battleShaderVariantCollection='054f64'
        state.battleShaderVariantCountBefore=primary.before
        state.battleShaderVariantCountAfter=primary.after
        state.battleShaderVariantsAdded=primary.added
        state.battleShaderVariantTotalCountBefore=totalBefore
        state.battleShaderVariantTotalCountAfter=totalAfter
        state.battleShaderVariantsAddedTotal=totalAdded
        state.battleShaderVariantWarm=true
      end)
      if not okWarm then state.battleShaderVariantError=tostring(warmError) end
      -- Keep the verified name, but do not expose official masked placeholders
      -- when the matching official extension bundle is available.
      local missingTextKeys={}
      local localizedTextFields=0
      local function unresolvedText(value,key)
        return value==nil or value=='' or value=='******' or value==key
          or type(value)=='number'
          or (type(value)=='string' and (value:match('^%*+$')~=nil
            or value:match('^Unit_')~=nil or value:match('^Item_')~=nil
            or value:match('^Skill_')~=nil))
      end
      local function restoreLanguage(cfg,tableName,id,fields,level)
        if not cfg or cfg:GetError() then return cfg end
        for _,field in ipairs(fields) do
          local current=cfg[field]
          local key=tableName..'_'..field:sub(3)..'_'..tostring(id)
          local candidates={}
          if level~=nil then candidates[#candidates+1]=key..'_'..tostring(level) end
          candidates[#candidates+1]=key
          local unresolved=unresolvedText(current,candidates[1])
            or unresolvedText(current,candidates[#candidates])
            or (type(current)=='string' and current:match('^%d+$')~=nil)
          local restored=false
          for _,candidate in ipairs(candidates) do
            local ok,value=pcall(function() return CS.LanguageMgr.GetLanguageValue(0,candidate) end)
            value=ok and tostring(value or '') or ''
            if value~='' and value~='******' then
              cfg[field]=value;localizedTextFields=localizedTextFields+1
              restored=true;break
            end
          end
          if not restored and unresolved then missingTextKeys[#missingTextKeys+1]=candidates[1] end
        end
        return cfg
      end
      local unitGetter=(previous and previous.unitGetter) or CData_Unit.GetValue_ByID
      local itemGetter=(previous and previous.itemGetter) or CData_Item.GetValue_ByItemId
      state.unitGetter=unitGetter;state.itemGetter=itemGetter
      local function fillMissing(cfg,fallback)
        if not cfg then return cfg end
        for field,value in pairs(fallback or {}) do
          local current=cfg[field]
          local unresolved=unresolvedText(current)
            or (type(current)=='string' and current:match('^%d+$')~=nil)
          if unresolved then cfg[field]=value end
        end
        return cfg
      end
      CData_Unit.GetValue_ByID=function(self,id,...)
        local cfg=unitGetter(self,id,...)
        if tonumber(id)==2347 then
          restoreLanguage(cfg,'Unit',id,{'m_mName','m_mHeroDesignation','m_mFeature',
            'm_mGetDesc','m_mDescribe','m_mShare'})
          fillMissing(cfg,{m_mName='伊希尔卓菈',m_mHeroDesignation='春之挽歌',
            m_mFeature='漫长凛冬，始于一片飞雪。',
            m_mGetDesc='时间是最古老的背叛者，而我只是让他们免遭背叛之苦。',
            m_mDescribe='唯有冰冷的心，方能承载这寒冰王冠。',
            m_mShare='臣服吧，我将赐予你永恒的庇护！'})
        elseif tonumber(id)==2369 then
          restoreLanguage(cfg,'Unit',id,{'m_mName','m_mHeroDesignation','m_mFeature',
            'm_mGetDesc','m_mDescribe','m_mShare'})
          fillMissing(cfg,{m_mName='瑟芮妮缇',
            m_mHeroDesignation='白银之歌游骑',
            m_mFeature='心有所向，迷途亦能归返。',
            m_mGetDesc='她为了保存当前的无暇，亲手取消了未来。',
            m_mDescribe='这世界，比看上去更温柔，也更残酷。',
            m_mShare='心有所向，迷途亦能归返。'})
        end
        return cfg
      end
      CData_Item.GetValue_ByItemId=function(self,id,...)
        local cfg=itemGetter(self,id,...)
        if tonumber(id)==20347 then
          restoreLanguage(cfg,'Item',id,{'m_mItemName','m_mItemDesc'})
          fillMissing(cfg,{m_mItemName='伊希尔卓菈',m_mItemDesc='英雄：伊希尔卓菈'})
        elseif tonumber(id)==20369 then
          restoreLanguage(cfg,'Item',id,{'m_mItemName','m_mItemDesc'})
          fillMissing(cfg,{m_mItemName='瑟芮妮缇',m_mItemDesc='英雄：瑟芮妮缇'})
        end
        return cfg
      end
      local awakeningAgent=CData_Awakening
      local function awakeningHeroId(value)
        local id=tonumber(value)
        if id==2347 or id==20347 then return 2347 end
        if id==2369 or id==20369 then return 2369 end
        if type(value)=='table' then
          for _,field in ipairs({'iBaseId','iHeroId','heroId','baseId','m_iBaseId'}) do
            local ok,nested=pcall(function() return value[field] end)
            id=ok and tonumber(nested) or nil
            if id==2347 or id==20347 then return 2347 end
            if id==2369 or id==20369 then return 2369 end
          end
        end
        return nil
      end
      local descriptions={
        [1]='终结技结束后，下一次触发天赋时，将生成<color="#4A9DF2">3</color>层<color="#28d37c">[323471]</color>。',
        [2]='攻击+<color="#1e8852">300</color>',
        [3]='每<color="#4A9DF2">3</color>次普通攻击，回复自身<color="#4A9DF2">5</color>怒气。',
        [4]='自然回怒+<color="#1e8852">1</color>',
        [5]='携带<color="#fd4540">[323472]</color>的敌人死亡时，会对周围<color="#4A9DF2">1</color>格范围的敌人附加<color="#fd4540">[321740]</color>，持续<color="#4A9DF2">3</color>秒。',
      }
      local serenityDescriptions={
        [1]='普通攻击的箭矢弹射次数+<color="#4A9DF2">1</color>。',
        [2]='攻击+<color="#1e8852">300</color>',
        [3]='强化终结技【踏风贯林】：引导期间每叠加<color="#4A9DF2">3</color>次，对范围内敌人额外造成<color="#4A9DF2">200%</color>的伤害，并使自身伤害提升<color="#4A9DF2">25%</color>。',
        [4]='物理穿透+<color="#1e8852">800</color>',
        [5]='强化终结技【踏风贯林】：伤害提升效果额外+<color="#4A9DF2">10%</color>。',
      }
      if awakeningAgent and type(awakeningAgent.GetValue_ByHeroIDAndAwakeningID)=='function' then
        local awakeningGetter=(previous and previous.awakeningGetter)
          or awakeningAgent.GetValue_ByHeroIDAndAwakeningID
        state.awakeningGetter=awakeningGetter
        awakeningAgent.GetValue_ByHeroIDAndAwakeningID=function(self,heroId,awakeningId,...)
          local cfg=awakeningGetter(self,heroId,awakeningId,...)
          local hero=awakeningHeroId(heroId)
          local level=tonumber(awakeningId)
          local description=hero==2347 and descriptions[level]
            or hero==2369 and serenityDescriptions[level]
          if description then
            if cfg then cfg.m_mAwakeningDesc=description
            else fillMissing(cfg,{m_mAwakeningDesc=description}) end
          end
          return cfg
        end
      else
        state.awakeningError='CData_Awakening.GetValue_ByHeroIDAndAwakeningID unavailable'
      end
      local function patchAwakeningUi(moduleName)
        local ok,module=pcall(require,moduleName)
        if not ok or type(module)~='table' then return end
        for _,methodName in ipairs({'GetAwakeningConfig','GetAwakeningDescText'}) do
          local original=module[methodName]
          if type(original)=='function' and not state['awakeningUi_'..moduleName..'_'..methodName] then
            module[methodName]=function(...)
              local args=table.pack(...)
              local results=table.pack(original(table.unpack(args,1,args.n)))
              local hero,level
              for _,value in ipairs(args) do
                hero=hero or awakeningHeroId(value)
                local numeric=tonumber(value)
                if not level and numeric and numeric>=1 and numeric<=5 then level=numeric end
              end
              if descriptions and serenityDescriptions and (hero==2347 or hero==2369) and level then
                local description=hero==2347 and descriptions[level] or serenityDescriptions[level]
                if methodName=='GetAwakeningDescText' and type(results[1])=='string'
                  and (results[1]:match('^%*+$') or results[1]=='******') then
                  results[1]=description
                elseif methodName=='GetAwakeningConfig' and results[1]~=nil
                  and (results[1].m_mAwakeningDesc=='******'
                    or tostring(results[1].m_mAwakeningDesc or ''):match('^%*+$')) then
                  results[1].m_mAwakeningDesc=description
                end
              end
              return table.unpack(results,1,results.n)
            end
            state['awakeningUi_'..moduleName..'_'..methodName]=true
          end
        end
      end
      patchAwakeningUi('UI/Widgets/Awakening/Panel_AwakeningLevelData')
      patchAwakeningUi('UI/Widgets/Awakening/Panel_AwakeningDetailData')
      local skillIds={[234701]=true,[234703]=true,[234705]=true,[234707]=true,
        [234709]=true,
        [234730]=true,[234750]=true,[234760]=true,[234770]=true,[234780]=true,
        [234737]=true,[234799]=true,
        [236901]=true,[236903]=true,[236907]=true,[236908]=true,[236909]=true,
        [236930]=true,[236940]=true,[236950]=true,
        [236960]=true,[236970]=true,[236980]=true,[236998]=true,[236999]=true}
      local function normalizeSkillId(value)
        local id=tonumber(value)
        if id then return id end
        local ok,first=pcall(function() return value:GetValue(0) end)
        if ok then return tonumber(first) end
        ok,first=pcall(function() return value[0] end)
        if ok then return tonumber(first) end
        return nil
      end
      local skillAgent=CData_Skill
      if skillAgent and type(skillAgent.GetValue_ByIDAndSkillLevel)=='function' then
        local skillGetter=(previous and previous.skillGetter)
          or skillAgent.GetValue_ByIDAndSkillLevel
        state.skillGetter=skillGetter
        skillAgent.GetValue_ByIDAndSkillLevel=function(self,id,level,...)
          local cfg=skillGetter(self,id,level,...)
          local skillId=normalizeSkillId(id)
          if skillId and skillIds[skillId] then
            restoreLanguage(cfg,'Skill',skillId,{'m_mSkillName','m_mSkillDesc',
              'm_mSkillSimpleDesc','m_mBuffName'},level)
            local serenityFallbacks={
              [236901]={m_mSkillName='物理攻击',m_mSkillDesc='攻击对范围内<color="#4A9DF2">{skm2}</color>个敌人造成<color="#4A9DF2">{skm1}%</color>的伤害，随后箭矢可在目标附近继续弹射最多<color="#4A9DF2">{skm3}</color>次。'},
              [236903]={m_mSkillName='踏风贯林',m_mSkillDesc='可以选择并位移至<color="#4A9DF2">{skm3}</color>格范围内一个地面地块，随后开启引导一次强力射击，最多持续<color="#4A9DF2">{skm4}</color>秒，停止普通攻击并每秒获得<color="#4A9DF2">{skm5}%</color>伤害提升和<color="#4A9DF2">{skm6}%</color>攻击间隔降低，最多叠加<color="#4A9DF2">{skm7}</color>次。可以再次释放终结技结束引导，对范围内最多<color="#4A9DF2">{skm2}</color>个敌人造成<color="#4A9DF2">{skm1}%</color>的范围伤害并击退地面目标。引导结束后伤害提升和攻速加成将根据引导时长延续，最长持续<color="#4A9DF2">{skm7}</color>秒，在引导持续<color="#4A9DF2">{skm7}</color>秒后达到最大值。',m_mSkillSimpleDesc='技能消耗-{sk1}'},
              [236907]={m_mSkillName='森林之息',m_mSkillDesc='终结技引导期间，每秒为周围<color="#4A9DF2">{skm1}</color>格范围内的友方附加<color="#28d37c">[100104,param11]</color>。',m_mSkillSimpleDesc='伤害提升+{sk1}%'},
              [236908]={m_mSkillName='落英之蚀',m_mSkillDesc='攻击对携带<color="#fd4540">[200109]</color>的目标额外造成<color="#4A9DF2">1</color>次<color="#4A9DF2">{skm1}%</color>的伤害。<color="#28d37c">[323690]</color>状态下，攻击会对伤害的目标附加<color="#4A9DF2">1</color>层<color="#fd4540">[200109,param2]</color>。',m_mSkillSimpleDesc='伤害提升持续时间+{sk1}秒'},
              [236909]={m_mSkillName='踏风贯林',m_mSkillDesc='可以选择并位移至<color="#4A9DF2">{skm3}</color>格范围内一个地面地块，随后开启引导一次强力射击，最多持续<color="#4A9DF2">{skm4}</color>秒，停止普通攻击并每秒获得<color="#4A9DF2">{skm5}%</color>伤害提升和<color="#4A9DF2">{skm6}%</color>攻击间隔降低，最多叠加<color="#4A9DF2">{skm7}</color>次。可以再次释放终结技结束引导，对范围内最多<color="#4A9DF2">{skm2}</color>个敌人造成<color="#4A9DF2">{skm1}%</color>的范围伤害并击退地面目标。引导结束后伤害提升和攻速加成将根据引导时长延续，最长持续<color="#4A9DF2">{skm7}</color>秒，在引导持续<color="#4A9DF2">{skm7}</color>秒后达到最大值。'},
              [236930]={m_mSkillName='英雄天赋',m_mSkillDesc='每<color="#4A9DF2">{skm1}</color>秒，下一次攻击会使自身进入<color="#28d37c">[323690,param2]</color>状态。'},
              [236940]={m_mSkillName='英雄天赋',m_mSkillDesc='每<color="#4A9DF2">{skm1}</color>秒，下一次攻击会使自身进入<color="#28d37c">[323690,param2]</color>状态。敌方单位进入攻击范围时对其附加<color="#4A9DF2">{skm2}</color>层<color="#fd4540">[200109,param4]</color>。'},
              [236950]={m_mSkillName='英雄天赋',m_mSkillDesc='上场后的下一次攻击可立即触发<color="#28d37c">[323690]</color>，终结技开启时，立即刷新<color="#28d37c">[323690]</color>的冷却时间。'},
            }
            serenityFallbacks[236960]={m_mSkillName='觉醒强化',m_mSkillDesc='普通攻击的箭矢弹射次数+<color="#4A9DF2">1</color>。'}
            serenityFallbacks[236970]={m_mSkillName='觉醒强化',m_mSkillDesc='强化终结技【踏风贯林】：引导期间每叠加<color="#4A9DF2">{sk3}</color>次，对范围内敌人额外造成<color="#4A9DF2">{sk1}%</color>的伤害，并使自身伤害提升<color="#4A9DF2">{sk4}%</color>。'}
            serenityFallbacks[236980]={m_mSkillName='觉醒强化',m_mSkillDesc='强化终结技【踏风贯林】：伤害提升效果额外+<color="#4A9DF2">{sk1}%</color>。'}
            serenityFallbacks[236998]={m_mSkillName='费用降低：竞技场',m_mSkillDesc='在竞技场中费用-<color="#4A9DF2">{skm1}</color>。',m_mSkillSimpleDesc='在竞技场中费用-<color="#4A9DF2">{skm1}</color>。'}
            if skillId==236999 and cfg then
              -- generic hidden relation skill (skill_300050); other heroes ship it with empty text
              for _,f in ipairs({'m_mSkillName','m_mSkillDesc','m_mSkillSimpleDesc','m_mBuffName'}) do
                if unresolvedText(cfg[f]) then cfg[f]='' end
              end
            end
            if skillId>=236900 then fillMissing(cfg,serenityFallbacks[skillId]) end
            if skillId>=236900 and cfg and unresolvedText(cfg.m_mSkillSimpleDesc)
              and not unresolvedText(cfg.m_mSkillDesc) then
              cfg.m_mSkillSimpleDesc=cfg.m_mSkillDesc
            end
            if skillId==234703 and cfg and tostring(cfg.m_SkillMedia or '')=='skill_2347_2.mp4' then
              local mediaPath=path..'/Videos/skill_2347_2.mp4'
              if not CS.System.IO.File.Exists(mediaPath) then cfg.m_SkillMedia='' end
            end
            local fallback=({
              [234701]={m_mSkillName='魔法攻击',m_mSkillDesc='对范围内最多<color="#4A9DF2">{skm1}</color>名敌人造成<color="#4A9DF2">{skm2}%</color>的范围魔法伤害。若攻击的敌人处于<color="#28d37c">[323471]</color>中，则触发<color="#4A9DF2">1</color>次<color="#28d37c">[323471]</color>。',m_mSkillSimpleDesc='伤害+{sk1}%'},
              [234709]={m_mSkillName='魔法攻击',m_mSkillDesc='对范围内最多<color="#4A9DF2">5</color>名敌人造成<color="#4A9DF2">100%</color>的范围魔法伤害。若攻击的敌人处于<color="#28d37c">[323471]</color>中，则触发<color="#4A9DF2">1</color>次<color="#28d37c">[323471]</color>。',m_mSkillSimpleDesc='伤害+{sk1}%'},
              [234703]={m_mSkillName='凛冬荆棘',m_mSkillDesc='开启后，攻击间隔降低<color="#4A9DF2">{skm1}%</color>、普攻目标数增加<color="#4A9DF2">{skm2}</color>，随后在范围内所有可部署地面地块生成<color="#28d37c">[323471]</color>并强化其效果：触发时，对周围<color="#4A9DF2">1</color>格范围内的敌人造成<color="#4A9DF2">{skm3}%</color>的范围魔法伤害并附加<color="#fd4540">[200041,param5]</color>，持续<color="#4A9DF2">{skm4}</color>秒。终结技结束时，清除所有<color="#28d37c">[323471]</color>。',m_mSkillSimpleDesc='持续时间+{sk1}秒'},
              [234705]={m_mSkillName='裂霜之隙',m_mSkillDesc='处于冻土中的敌人，被附加<color="#fd4540">[321740]</color>时将额外被附加<color="#fd4540">[200085,param3]</color>和<color="#fd4540">[200064,param3]</color>。被附加<color="#fd4540">[200041]</color>时，则改为附加<color="#fd4540">[200100,param3]</color>和<color="#fd4540">[200079,param3]</color>。',m_mSkillSimpleDesc='易伤+{sk1}%'},
              [234707]={m_mSkillName='霜纱庇护',m_mSkillDesc='场上友方英雄对敌人附加<color="#fd4540">[321740]</color>或<color="#fd4540">[200041]</color>时，为其赋予相当于自身最大生命值<color="#4A9DF2">{skm1}%</color>的护盾，持续<color="#4A9DF2">{skm2}</color>秒。每名英雄每<color="#4A9DF2">{skm3}</color>秒内最多触发<color="#4A9DF2">1</color>次。',m_mSkillSimpleDesc='护盾+{sk1}%'},
              [234730]={m_mSkillDesc='每隔<color="#4A9DF2">{skm1}</color>秒，在攻击范围内的地面地块上生成<color="#4A9DF2">1</color>层持续<color="#4A9DF2">{skm2}</color>秒的<color="#28d37c">[323471]</color>。'},
              [234750]={m_mSkillDesc='每隔<color="#4A9DF2">{skm1}</color>秒，在攻击范围内的地面地块上生成<color="#4A9DF2">1</color>层持续<color="#4A9DF2">{skm2}</color>秒的<color="#28d37c">[323471]</color>。处于<color="#28d37c">[323471]</color>上的敌人受到或者免疫<color="#fd4540">[200041]</color>效果时，对其附加<color="#fd4540">[323472]</color>，持续<color="#4A9DF2">{skm3}</color>秒。每个敌人每<color="#4A9DF2">{skm4}</color>秒内最多触发<color="#4A9DF2">1</color>次。'},
              [234760]={m_mSkillDesc='携带<color="#fd4540">[323472]</color>的敌人死亡时，会对周围<color="#4A9DF2">1</color>格范围的敌人附加<color="#fd4540">[321740]</color>，持续<color="#4A9DF2">{skm1}</color>秒。'},
              [234770]={m_mSkillDesc='每<color="#4A9DF2">{skm1}</color>次普通攻击，回复自身<color="#4A9DF2">{skm2}</color>怒气。'},
              [234780]={m_mSkillDesc='终结技结束后，下一次触发天赋时，将生成<color="#4A9DF2">{skm1}</color>层<color="#28d37c">[323471]</color>。'},
            })[skillId]
            if fallback and (skillId==234730 or skillId==234750
              or skillId==234760 or skillId==234770 or skillId==234780) then
              fallback.m_mSkillName=(skillId==234730 or skillId==234750)
                and '英雄天赋' or '觉醒强化'
              fallback.m_mSkillSimpleDesc=fallback.m_mSkillDesc
            end
            -- 234709 has a different derived-parameter order from 234701.
            if skillId==234709 and cfg then cfg.m_mSkillDesc=fallback.m_mSkillDesc end
            fillMissing(cfg,fallback)
            if (skillId==234737 or skillId==234799) and cfg then
              -- These hidden linkage skills have no player-facing description.
              for _,field in ipairs({'m_mSkillName','m_mSkillDesc','m_mSkillSimpleDesc','m_mBuffName'}) do
                if unresolvedText(cfg[field]) then cfg[field]='' end
              end
            end
          end
          return cfg
        end
      else
        state.skillError='CData_Skill.GetValue_ByIDAndSkillLevel unavailable'
      end
      local skillDescriptionFallbacks={
        [234730]='每隔<color="#4A9DF2">{skm1}</color>秒，在攻击范围内的地面地块上生成<color="#4A9DF2">1</color>层持续<color="#4A9DF2">{skm2}</color>秒的<color="#28d37c">[323471]</color>。',
        [234750]='每隔<color="#4A9DF2">{skm1}</color>秒，在攻击范围内的地面地块上生成<color="#4A9DF2">1</color>层持续<color="#4A9DF2">{skm2}</color>秒的<color="#28d37c">[323471]</color>。处于<color="#28d37c">[323471]</color>上的敌人受到或者免疫<color="#fd4540">[200041]</color>效果时，对其附加<color="#fd4540">[323472]</color>，持续<color="#4A9DF2">{skm3}</color>秒。每个敌人每<color="#4A9DF2">{skm4}</color>秒内最多触发<color="#4A9DF2">1</color>次。',
        [234760]='携带<color="#fd4540">[323472]</color>的敌人死亡时，会对周围<color="#4A9DF2">1</color>格范围的敌人附加<color="#fd4540">[321740]</color>，持续<color="#4A9DF2">{skm1}</color>秒。',
        [234770]='每<color="#4A9DF2">{skm1}</color>次普通攻击，回复自身<color="#4A9DF2">{skm2}</color>怒气。',
        [234780]='终结技结束后，下一次触发天赋时，将生成<color="#4A9DF2">{skm1}</color>层<color="#28d37c">[323471]</color>。',
      }
      state.patchedSkillDesEnvs={}
      local function patchSkillDesEnv(env)
        if type(env)~='table' or state.patchedSkillDesEnvs[env] then return false end
        local replace=env.SkillDesMatchReplace
        if type(replace)~='function' then return false end
        state.patchedSkillDesEnvs[env]=true
        env.SkillDesMatchReplace=function(...)
          local args=table.pack(...)
          local id=normalizeSkillId(args[1])
          local description=args[2]
          local fallback=skillDescriptionFallbacks[id]
          local missing=description==nil or description=='' or description=='******'
            or (type(description)=='string' and description:match('^%*+$')~=nil)
          if fallback and missing then args[2]=fallback end
          return replace(table.unpack(args,1,args.n))
        end
        return true
      end
      local function patchModuleEnvs(moduleName,methodNames)
        local ok,module=pcall(require,moduleName)
        if not ok or type(module)~='table' then return end
        local methods=methodNames or module
        for methodName,method in pairs(methods) do
          if methodNames then method=module[methodName] end
          if type(method)=='function' and debug and type(debug.getupvalue)=='function' then
            for index=1,32 do
              local name,value=debug.getupvalue(method,index)
              if name==nil then break end
              if name=='_ENV' and patchSkillDesEnv(value) then
                state.skillDesEnvCount=(state.skillDesEnvCount or 0)+1
                break
              end
            end
          end
        end
      end
      patchSkillDesEnv(_G)
      patchModuleEnvs('UI/Form_CharactorMain')
      patchModuleEnvs('UI/Widgets/Awakening/Panel_AwakeningDetailData')
      patchModuleEnvs('UI/Widgets/Awakening/Panel_AwakeningDetail')
      patchModuleEnvs('UI/Widgets/Awakening/Panel_AwakeningLevelData')
      if not next(state.patchedSkillDesEnvs) then
        state.skillDesMatchReplaceError='SkillDesMatchReplace unavailable in loaded UI environments'
      end
      local function patchIngridLotteryInstantiation()
        local okForm,form=pcall(require,'UI/Form_Lottery')
        if not okForm or type(form)~='table' then
          state.ingridLotteryShimError='UI/Form_Lottery unavailable: '..tostring(form)
          return
        end
        local original=form._RefreshLotteryBoxes
        if type(original)~='function' then
          state.ingridLotteryShimError='Form_Lottery._RefreshLotteryBoxes unavailable'
          return
        end
        if form.__worIngridLotteryShim then return end
        local instantiate=ResourceManager and ResourceManager.InstantiateAsync
        if type(instantiate)~='function' then
          state.ingridLotteryShimError='ResourceManager.InstantiateAsync unavailable'
          return
        end
        form._RefreshLotteryBoxes=function(self,...)
          local pool=self.m_CurrentPool
          local poolId=tonumber(pool and pool.m_PoolId)
          local boxName=tostring(pool and pool.m_LotteryBoxPrefab or '')
          local container=self.m_BoxesContainer
          if poolId~=49055 or boxName~='Panel_LotteryFaction_LimitUp_Lord_Ingrid_02'
            or not container or type(container.InstantiateAsync)=='function' then
            return original(self,...)
          end
          -- This client build exposes m_BoxesContainer as a plain GameObject,
          -- while the official Form_Lottery implementation calls the project
          -- wrapper method InstantiateAsync on it. Call the lower-level
          -- ResourceManager entry point to avoid re-entering UIBase's wrapper.
          local proxy=setmetatable({}, {
            __index=function(_,key)
              if key=='InstantiateAsync' then
                return function(_,assetName,resourceType,callback,parent)
                  state.ingridLotteryInstantiateCalls=(state.ingridLotteryInstantiateCalls or 0)+1
                  return instantiate(assetName,resourceType,callback,parent)
                end
              end
              if key=='Valid' then return function() return container:Valid() end end
              return container[key]
            end,
            __newindex=function(_,key,value) container[key]=value end,
          })
          self.m_BoxesContainer=proxy
          local result=table.pack(pcall(original,self,...))
          self.m_BoxesContainer=container
          if not result[1] then
            state.ingridLotteryShimError=tostring(result[2])
            error(result[2])
          end
          return table.unpack(result,2,result.n)
        end
        form.__worIngridLotteryShim=true
        state.ingridLotteryShimInstalled=true
      end
      patchIngridLotteryInstantiation()
      -- Unity renders an unresolved particle material as a solid square. Keep
      -- valid character effects, but disable only renderers whose shader failed
      -- to resolve so previews and skins do not show diagnostic quads.
      local function loadOfflineTexture(bundleName,textureName)
        local cacheKey=bundleName..'/'..textureName
        if state.textureBundles[cacheKey] then return state.textureBundles[cacheKey] end
        local bundlePath=path..'/OfflineShape/v1/AutoGen/Art/Effects/Texture/'..bundleName..'.unity3d'
        local okBundle,bundle=pcall(function() return CS.UnityEngine.AssetBundle.LoadFromFile(bundlePath) end)
        if not okBundle or not bundle then
          state.textureErrors[#state.textureErrors+1]=cacheKey..' bundle='..tostring(okBundle)..':'..tostring(bundle)
          return nil
        end
        local texture
        local okAsset=pcall(function()
          local names=bundle:GetAllAssetNames()
          for i=0,names.Length-1 do
            local assetName=tostring(names[i])
            if assetName:find(textureName,1,true) then
              texture=bundle:LoadAsset(assetName,typeof(CS.UnityEngine.Texture2D))
              if texture then break end
            end
          end
          if not texture then
            local assets=bundle:LoadAllAssets(typeof(CS.UnityEngine.Texture2D))
            for i=0,assets.Length-1 do
              local item=assets[i]
              if item and tostring(item.name)==textureName then texture=item;break end
            end
          end
        end)
        if not okAsset or not texture then
          state.textureErrors[#state.textureErrors+1]=cacheKey..' asset='..tostring(okAsset)..':'..tostring(texture)
          return nil
        end
        state.textureBundles[cacheKey]={bundle=bundle,texture=texture}
        return state.textureBundles[cacheKey]
      end
      local function sanitizePreviewFx()
        local ok,controller=pcall(function() return mtHeroShow().m_HeroModelController end)
        local model=controller and controller.m_CurHeroModel
        local root=model and model.m_ModelRoot and (model.m_ModelRoot.gameObject or model.m_ModelRoot)
        local globalScan=not root
        local baseId=nil
        for _,field in ipairs({'m_BaseId','m_HeroId','m_HeroID','m_UnitId','m_UnitID'}) do
          local ok,value=pcall(function() return model[field] end)
          if ok and tonumber(value) then baseId=tonumber(value);break end
        end
        local okComponents,components=pcall(function()
          if root then return root:GetComponentsInChildren(typeof(CS.UnityEngine.ParticleSystemRenderer),true) end
          return CS.UnityEngine.Object.FindObjectsOfType(typeof(CS.UnityEngine.ParticleSystemRenderer))
        end)
        if not okComponents or not components then return end
        for i=0,components.Length-1 do
          local renderer=components[i]
          if globalScan then
            local t=renderer.transform
            local matched=false
            for depth=1,8 do
              if not t then break end
              local name=tostring(t.name or ''):lower()
              if name:find('2347',1,true) or name:find('skill_2347',1,true) then matched=true;break end
              t=t.parent
            end
            if not matched then renderer=nil end
          end
          local rootName=tostring(root and root.name or ''):lower()
          if renderer and not globalScan and baseId~=2347 and baseId~=234711
            and not rootName:find('2347',1,true) then renderer=nil end
          if renderer then
          local okNode,node=pcall(function() return tostring(renderer.gameObject.name) end)
          local okMatName,matText=pcall(function() return tostring(renderer.sharedMaterial and renderer.sharedMaterial.name or '') end)
          local diagnostic=(okNode and node or '')..'\t'..(okMatName and matText or '')
          if matText=='unit_2347_high_14' then
            local resource=loadOfflineTexture('ui_fx_ui_expedition_add','fx_ui_Expedition_Christmas_snow_xue_02')
            if resource then
              local okRepair=pcall(function() renderer.sharedMaterial:SetTexture('_MainTex',resource.texture) end)
              if okRepair then state.snowTextureRepairs=(state.snowTextureRepairs or 0)+1 end
            end
          end
          if matText=='unit_234711_high_20' then
            local resource=loadOfflineTexture('Star_low_add','Star_dch_01')
            if resource then
              local okRepair=pcall(function() renderer.sharedMaterial:SetTexture('_MainTex',resource.texture) end)
              if okRepair then state.skinStarRepairs=(state.skinStarRepairs or 0)+1 end
            end
          end
          if not state.fxDiagnosticNames[diagnostic] then
            state.fxDiagnosticNames[diagnostic]=true
            local details={diagnostic}
            local okMat,mat=pcall(function() return renderer.sharedMaterial end)
            if okMat and mat then
              local okShader,shader=pcall(function() return mat.shader end)
              if okShader and shader then
                details[#details+1]='shader='..tostring(shader.name)..';supported='..tostring(shader.isSupported)
              else details[#details+1]='shader=unavailable' end
              local okProps,props=pcall(function() return mat:GetTexturePropertyNames() end)
              if okProps and props then
                for j=0,props.Length-1 do
                  local prop=tostring(props[j])
                  local okTex,tex=pcall(function() return mat:GetTexture(prop) end)
                  details[#details+1]=prop..'='..(okTex and tex and tostring(tex.name) or 'nil')
                end
              end
            else details[#details+1]='material=unavailable' end
            state.fxDiagnostics[#state.fxDiagnostics+1]=table.concat(details,' ')
          end
          local invalid=false
          local okMaterial,material=pcall(function() return renderer.sharedMaterial end)
          if okMaterial and material then
            local okShader,shader=pcall(function() return material.shader end)
            invalid=okShader and shader
              and tostring(shader.name)=='Hidden/InternalErrorShader' or false
          end
          if invalid then
            local okNode,node=pcall(function() return tostring(renderer.gameObject.name) end)
            local okMatName,matText=pcall(function() return tostring(material and material.name or '') end)
            local label=(okNode and node or '')..' '..(okMatName and matText or '')
            local bundleKey='glow'
            if label:lower():find('trail',1,true) or label:lower():find('heart',1,true) then bundleKey='trail'
            elseif label:lower():find('ice',1,true) or label:lower():find('snow',1,true) then bundleKey='star' end
            local repaired=false
            local bundle=state.textureBundles[bundleKey]
            if not bundle then
              local bundleName=({star='Star_low_add',glow='Glow_low_add',trail='Trail_low_add'})[bundleKey]
              local bundlePath=path..'/AutoGen/Art/Effects/Texture/'..bundleName..'.unity3d'
              local okBundle,loaded=pcall(function() return CS.UnityEngine.AssetBundle.LoadFromFile(bundlePath) end)
              if okBundle and loaded then state.textureBundles[bundleKey]=loaded;bundle=loaded end
            end
            if bundle and material then
              local okNames,names=pcall(function() return bundle:GetAllAssetNames() end)
              if okNames and names then
                for j=0,names.Length-1 do
                  local assetName=tostring(names[j])
                  local want=(bundleKey=='star' and assetName:lower():find('star',1,true))
                    or (bundleKey=='trail' and assetName:lower():find('trail',1,true))
                    or (bundleKey=='glow' and assetName:lower():find('glow',1,true))
                  if want then
                    local okTexture,texture=pcall(function()
                      return bundle:LoadAsset(assetName,typeof(CS.UnityEngine.Texture2D))
                    end)
                    if okTexture and texture then
                      pcall(function() material:SetTexture('_MainTex',texture) end)
                      pcall(function() material.mainTexture=texture end)
                      repaired=true;invalid=false;break
                    end
                  end
                end
              end
            end
          end
          if invalid then
            pcall(function() renderer.enabled=false end)
            state.disabledParticleRenderers=(state.disabledParticleRenderers or 0)+1
            local _,nodeName=pcall(function() return tostring(renderer.gameObject.name) end)
            local _,matName=pcall(function() return tostring(material and material.name or '') end)
            state.disabledParticleNames[#state.disabledParticleNames+1]=tostring(nodeName)..'\t'..tostring(matName)
          end
          end
        end
        pcall(function()
          local lines={'disabled='..tostring(state.disabledParticleRenderers or 0),
            'snowRepairs='..tostring(state.snowTextureRepairs or 0),
            'skinStarRepairs='..tostring(state.skinStarRepairs or 0)}
          for _,failure in ipairs(state.textureErrors or {}) do lines[#lines+1]='textureError='..failure end
          for _,detail in ipairs(state.fxDiagnostics or {}) do lines[#lines+1]='fx\t'..detail end
          for _,name in ipairs(state.disabledParticleNames or {}) do lines[#lines+1]=name end
          CS.System.IO.File.WriteAllText(
            tostring(CS.UnityEngine.Application.dataPath)..'/../_docs/ysildra_disabled_particles.txt',
            table.concat(lines,'\n'))
        end)
      end
      state.sanitizePreviewFx=sanitizePreviewFx
      local function hookPreviewModule(name)
        local ok,module=pcall(require,name)
        if not ok or type(module)~='table' then return end
        for methodName,method in pairs(module) do
          if type(method)=='function' and (methodName=='OnUpdate' or methodName=='_OnHeroLoaded'
            or methodName=='_RefreshHeroShow' or methodName=='RefreshHeroShow') then
            module[methodName]=function(self,...)
              local result=table.pack(method(self,...))
              pcall(sanitizePreviewFx)
              return table.unpack(result,1,result.n)
            end
          end
        end
      end
      hookPreviewModule('UI/Form_CharactorMain')
      hookPreviewModule('UI/Widgets/PlayerDetail/Panel_PlayerInfo')
      state.missingTextKeys=missingTextKeys
      state.localizedTextFields=localizedTextFields
      state.aliases=aliases;state.bannerAliases=bannerAliases
      state.bannerAliasCount=#bannerAliases
      state.entries=#queue;state.added=added
      state.replaced=replaced
      pcall(function()
        local lines={'version='..tostring(state.version),'entries='..tostring(#queue),'added='..tostring(added),'replaced='..tostring(replaced),
          'battleFxRoots='..tostring(roots.battleFx),
          'teamAttackFxRoots='..tostring(roots.teamAttackFx),
          'battleShaderVariantCollection='..tostring(state.battleShaderVariantCollection),
          'battleShaderVariantCountBefore='..tostring(state.battleShaderVariantCountBefore),
          'battleShaderVariantCountAfter='..tostring(state.battleShaderVariantCountAfter),
          'battleShaderVariantsAdded='..tostring(state.battleShaderVariantsAdded),
          'battleShaderVariantTotalCountBefore='..tostring(state.battleShaderVariantTotalCountBefore),
          'battleShaderVariantTotalCountAfter='..tostring(state.battleShaderVariantTotalCountAfter),
          'battleShaderVariantsAddedTotal='..tostring(state.battleShaderVariantsAddedTotal),
          'battleShaderVariantWarm='..tostring(state.battleShaderVariantWarm),
          'battleShaderVariantError='..tostring(state.battleShaderVariantError)}
        for collectionName,result in pairs(state.battleShaderCollections) do
          lines[#lines+1]='battleShaderCollection='..collectionName..'\tbefore='..tostring(result.before)
            ..'\tafter='..tostring(result.after)..'\tadded='..tostring(result.added)
            ..'\twarm='..tostring(result.warm)
        end
        for _,key in ipairs(queue) do
          lines[#lines+1]=tostring(key)..'\t'..tostring(incoming.m_hashMap[key])
        end
        CS.System.IO.File.WriteAllText(
          tostring(CS.UnityEngine.Application.dataPath)..'/../_docs/ysildra_display_state.txt',
          table.concat(lines,'\n'))
      end)
      state.installed=true
    end)
    if not ok then state.error=tostring(why) end
  end
end
