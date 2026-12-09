do
  if not rawget(_G, '__WOR_ACTIVITY_ART_PATCHED') then
    local ok, err = pcall(function()
      local root = tostring(CS.UnityEngine.Application.streamingAssetsPath)
        .. '/OfflineActivityArt/'
      local data = tostring(CS.System.IO.File.ReadAllText(root .. 'manifest.lua'))
      local manifest = assert(load(data, 'OfflineActivityArtManifest', 't', {}))()
      local loaded = {}
      local originalLoad = UIUtil.LoadSpriteFormCDN
      local function localSprite(path)
        local name = manifest[path]
        if not name then return nil end
        if loaded[name] then return loaded[name].sprite end
        local bundle = CS.UnityEngine.AssetBundle.LoadFromFile(root .. name)
        if not bundle then return nil end
        local names = bundle:GetAllAssetNames()
        for i = 0, names.Length - 1 do
          local asset = tostring(names[i])
          if asset:match('%.png$') or asset:match('%.jpg$') then
            local sprite = bundle:LoadAsset(asset, typeof(CS.UnityEngine.Sprite))
            if sprite then
              loaded[name] = {bundle=bundle, sprite=sprite}
              return sprite
            end
          end
        end
        bundle:Unload(false)
      end
      UIUtil.LoadSpriteFormCDN = function(path, callback, languages)
        local selected = UIUtil.ParseLanguageUrl(path, languages)
        local sprite = localSprite(selected) or localSprite(path)
        if sprite then
          if callback then callback(true, sprite, sprite.rect.width, sprite.rect.height) end
          return
        end
        return originalLoad(path, callback, languages)
      end
      _G.__WOR_ACTIVITY_ART_CACHE = loaded

      local novice = require('UI/Widgets/ActivityPage/ActPage_NoviceQuest')
      local originalInit = novice._InitUI
      novice._InitUI = function(self, ...)
        local act = self.m_actPage_data
        if not act or act.iActivityId ~= 2026110702 then return originalInit(self, ...) end
        -- The stock method only accepts an atlas sprite; this artwork is a standalone sprite.
        local art = act.sActivityPic
        act.sActivityPic = nil
        local result = table.pack(pcall(originalInit, self, ...))
        act.sActivityPic = art
        if not result[1] then error(result[2]) end
        UIUtil.SetImage(self.m_Image_Bg_Image, art)
        return table.unpack(result, 2, result.n)
      end
      _G.__WOR_ACTIVITY_ART_PATCHED = true
    end)
    if not ok then _G.__WOR_ACTIVITY_ART_ERROR = tostring(err) end
  end
end

do
  if not rawget(_G, '__WOR_PIRATE_BANNER_PATCHED') then
    local banner = require('UI/Component/ActivityMechanicBanner')
    local previous = banner.RefreshView
    banner.RefreshView = function(self, ...)
      local data = mtActivityData()
      local sub = data.SubData_Treasures
      if sub and sub:GetChapterTypeID() == 216 then
        local cdnGetter = data.GetActStage_MainCityBanner
          data.GetActStage_MainCityBanner = function()
            return 'zgame/activity/activity_treasuresinthedeep_pic_banner_cn.png'
          end
        local result = table.pack(pcall(previous, self, ...))
        data.GetActStage_MainCityBanner = cdnGetter
        if not result[1] then error(result[2]) end
        local image = self.m_Cache and self.m_Cache:Image('c_Banner')
          if image then image.preserveAspect = true end
        return table.unpack(result, 2, result.n)
      end
      return previous(self, ...)
    end
    _G.__WOR_PIRATE_BANNER_PATCHED = true
  end
end
