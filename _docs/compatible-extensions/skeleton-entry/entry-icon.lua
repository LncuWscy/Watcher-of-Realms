return function(state,button,form,root)
  local U=CS.UnityEngine
  root=root or tostring(U.Application.dataPath)..'/../_docs/compatible-extensions/skeleton-entry/'
  if not state.iconSprite then
    local texture=U.Texture2D(2,2)
    assert(U.ImageConversion.LoadImage(texture,CS.System.IO.File.ReadAllBytes(root..'entry-icon.png'),false),
      'Official skeleton entry icon could not be decoded')
    texture.name='OfflineSkeletonEntryTexture146'
    state.iconTexture=texture
    state.iconSprite=U.Sprite.Create(texture,U.Rect(0,0,texture.width,texture.height),U.Vector2(0.5,0.5),100)
    state.iconSprite.name='main_btn_littleskeleton_offline146'
  end
  local icon=assert(button.transform:Find('Image_Icon'))
  icon:GetComponent(typeof(U.UI.Image)).sprite=state.iconSprite
  icon:GetComponent(typeof(U.UI.Image)).preserveAspect=true
  icon:GetComponent(typeof(U.RectTransform)).sizeDelta=U.Vector2(100,84)
  if not state.iconEffectPending and not (state.iconEffectInstance and state.iconEffectInstance:Valid()) then
    state.iconEffectPending=true
    state.iconEffectUid=UIEffectManager:AddEffectToUI('fx_ui_Button_LittleSkeleton_01',form.m_csui,button,-1,
      U.Vector2.zero,U.Vector2.one,
      function(effect)state.iconEffectInstance=effect;state.iconEffectPending=false end,
      function()state.iconEffectInstance=nil;state.iconEffectPending=false end,true)
    if not state.iconEffectUid or state.iconEffectUid==0 then state.iconEffectPending=false end
  end
end
