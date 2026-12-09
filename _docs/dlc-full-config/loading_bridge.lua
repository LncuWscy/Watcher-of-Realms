-- Keep the loading job's listener upvalues while adapting its removed camera API.
return function(previous,globals)
  globals=globals or _G
  local manager=globals.CS.SettingManager
  if type(manager.Instance.EnableBgCamera)=='function' then return previous end
  local instance=setmetatable({}, {__index=function(_,key)return manager.Instance[key]end})
  instance.EnableBgCamera=function(_,enabled)
    local row=globals.CData_SLGMapData:GetValue_BySLGID(globals.mtDLCData():GetSLGID())
    assert(not row:GetError(),'DLC scene configuration unavailable')
    local scene=globals.CS.UnityEngine.SceneManagement.SceneManager.GetActiveScene()
    assert(scene.name==row.m_SceneName,'Cannot change a camera outside the active DLC scene')
    local object=globals.CS.UnityEngine.GameObject.Find('Main Camera')
    local camera=object and object:GetComponent('Camera')
    assert(camera,'DLC scene camera unavailable')
    camera.enabled=enabled
  end
  local setting=setmetatable({Instance=instance},{__index=manager})
  local cs=setmetatable({SettingManager=setting},{__index=globals.CS})
  local environment=setmetatable({CS=cs},{__index=globals})
  local copy=assert(load(string.dump(previous),'DLCLoadingCameraCompat','b',environment))
  for i=1,100 do
    local name=debug.getupvalue(previous,i)
    if not name then break end
    if name=='_ENV' then debug.setupvalue(copy,i,environment)
    else debug.upvaluejoin(copy,i,previous,i) end
  end
  return copy
end
