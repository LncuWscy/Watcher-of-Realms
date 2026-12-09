do
  if not rawget(_G,'__WOR_DLC_RUNTIME') then
    local root=tostring(CS.UnityEngine.Application.dataPath)..'/../_docs/dlc-full-config/'
    local readFile=assert(load(tostring(CS.System.IO.File.ReadAllText(
      tostring(CS.UnityEngine.Application.dataPath)..'/../_tools/runtime_file_reader.lua')),
      'UnicodeRuntimeFileReader','t',_G))()
    local function read(name)
      return readFile(root..name)
    end
    local plan=assert(load(read('bridge.lua'),'DLCClientBridge','t',_G))()({read=read})
    plan.protocol=assert(load(read('protocol.lua'),'DLCProtocolFactory','t',_G))()('WOR_DLC146_')
    plan.decorateStage=assert(load(read('stage_bridge.lua'),'DLCStageBridge','t',_G))()
    plan.decorateLoading=assert(load(read('loading_bridge.lua'),'DLCLoadingBridge','t',_G))()
    plan.resourceBarSound=assert(load(read('resource_bar.lua'),'DLCResourceBarSound','t',_G))()(_G)
    plan.decorateResult=assert(load(read('result_bridge.lua'),'DLCResultBridge','t',_G))()
    local catalog=assert(load(read('catalog.lua'),'DLCResourceCatalogData','t',{}))()
    plan.installCatalog=assert(load(read('resource_catalog.lua'),'DLCResourceCatalog','t',_G))()(catalog,_G)
    assert(load(read('install.lua'),'DLCClientInstaller','t',_G))()(plan)
  end
end

do
  if not rawget(_G,'__WOR_SKELETON') and not rawget(_G,'__WOR_SKIP_SKELETON_ENTRY') then
    local root=tostring(CS.UnityEngine.Application.dataPath)..'/../_docs/compatible-extensions/skeleton-entry/'
    local source=tostring(CS.System.IO.File.ReadAllText(root..'client.lua'))
    assert(load(source,'SkeletonEntryClient','t',_G))({entryOnly=true,folder='skeleton-entry'})
  end
end
