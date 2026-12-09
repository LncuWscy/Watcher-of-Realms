local options=... or {}
local entryOnly=options.entryOnly==true
assert(tostring(CS.UnityEngine.Application.dataPath):find('cxswz_dlc_validation',1,true) or entryOnly,
  'Full skeleton runtime has not passed delivery acceptance')
assert(not rawget(_G,'__WOR_SKELETON'),'Skeleton runtime already installed')
local folder=options.folder or 'skeleton'
assert(folder=='skeleton' or folder=='skeleton-entry','Invalid skeleton installation folder')
local root=tostring(CS.UnityEngine.Application.dataPath)..'/../_docs/compatible-extensions/'..folder..'/'
local readFile=assert(load(tostring(CS.System.IO.File.ReadAllText(
  tostring(CS.UnityEngine.Application.dataPath)..'/../_tools/runtime_file_reader.lua')),
  'UnicodeRuntimeFileReader','t',_G))()
local function read(name)
  return readFile(root..name)
end
local env=setmetatable({},{__index=_G})
assert(load(read('compat.lua'),'SkeletonCompatibility','t',_G))()(env)
local modules={}
local allowed=assert(load(read('modules.lua'),'SkeletonModules','t',{}))()
local config=assert(load(read('config.lua'),'SkeletonConfig','t',{}))()
local csTypes={int=typeof(CS.System.Int32),uint=typeof(CS.System.UInt32),
  float=typeof(CS.System.Single),string=typeof(CS.System.String),bool=typeof(CS.System.Boolean)}
local function arrayType(typ)
  if csTypes[typ] then return csTypes[typ] end
  if typ:sub(-2)=='[]' then return arrayType(typ:sub(1,-3)):MakeArrayType() end
  error('Unknown skeleton array type '..typ)
end
local function convert(typ,value)
  if typ:sub(-2)~='[]' then return value end
  local inner=typ:sub(1,-3)
  local result=CS.System.Array.CreateInstance(arrayType(inner),#value)
  for i,item in ipairs(value) do result[i-1]=convert(inner,item) end
  return result
end
local missing={GetError=function()return true end}
for name,tableData in pairs(config.tables) do
  local suffix={}
  for i,key in ipairs(tableData.keys) do suffix[i]=key:gsub('^m_','') end
  local byKey,all,groups={},{},{}
  for _,raw in ipairs(tableData.rows) do
    local row={GetError=function()return false end}
    for _,field in ipairs(tableData.schema) do
      local typ,key=field[1],field[2]
      if raw[key]~=nil then row[key]=convert(typ,raw[key])
      elseif typ=='string' and key:sub(1,3)=='m_m' then
        local ids={};for i,k in ipairs(tableData.keys) do ids[i]=tostring(raw[k]) end
        row[key]=tostring(CS.LanguageMgr.GetLanguageValue(0,name..'_'..key:sub(3)..'_'..table.concat(ids,'_')))
      end
    end
    local ids={};for i,key in ipairs(tableData.keys) do ids[i]=tostring(raw[key]) end
    byKey[table.concat(ids,':')]=row
    all[raw[tableData.keys[1]]]=row
    if #tableData.keys==2 then
      local first=raw[tableData.keys[1]];groups[first]=groups[first] or {}
      groups[first][raw[tableData.keys[2]]]=row
    end
  end
  local facade={}
  facade['GetValue_By'..table.concat(suffix,'And')]=function(_,...)
    local ids={...};for i,value in ipairs(ids) do ids[i]=tostring(value) end
    return byKey[table.concat(ids,':')] or missing
  end
  if #tableData.keys==2 then
    facade['GetValue_By'..suffix[1]]=function(_,key)return groups[key] or {} end
  end
  facade.GetAll=function()return #tableData.keys==2 and groups or all end
  facade.HasData=function(self,...)return not self['GetValue_By'..table.concat(suffix,'And')](self,...):GetError() end
  if name=='CommonConfig' then
    facade.GetNumber=function(_,key)
      local row=byKey[tostring(key)]
      if row then return tonumber(row.m_Paramter) or 0 end
      return CData_CommonConfig:GetNumber(key)
    end
  end
  env['CData_'..name]=facade
end
env.UIDefines=setmetatable({},{__index=UIDefines})
env.DocDefines=setmetatable({},{__index=DocDefines})
env.UINames={}
env.EventDefine=setmetatable({},{__index=EventDefine})
local function eventConstants(proto)
  for _,value in ipairs(proto) do
    if type(value)=='string' and value:find('Skeleton',1,true) and not value:find('/',1,true) then
      if EventDefine[value]==nil then EventDefine[value]=EventDefine:GetEventID(value) end
    end
  end
end
local registrations={}
env.RegisterLuaUI=function(name,definition,stack,fullscreen)
  registrations[name]={definition=definition,stack=stack,fullscreen=fullscreen}
end
local previousRequire=require
env.require=function(name)
  if modules[name] then return modules[name] end
  if name:sub(1,15)=='DocAgent/CData_' and env[name:sub(10)] then return env[name:sub(10)] end
  if not allowed[name] then return previousRequire(name) end
  local value=assert(load(read('modules/'..name..'.luac'),'@Skeleton/'..name,'b',env))()
  value=value or env[name:match('([^/]+)$')]
  modules[name]=value
  return value
end
env.require('UI/UIDefines')
env.require('Doc/DocDefines')
for name,id in pairs(env.UIDefines) do
  if name:find('LITTLESKELETON',1,true) then UIDefines[name]=id end
end
for id,name in pairs(env.UINames) do
  if name:find('LittleSkeleton',1,true) then UINames[id]=name end
end
for name,id in pairs(env.DocDefines) do
  if name:find('LittleSkeleton',1,true) then DocDefines[name]=id end
end
local events=assert(load(read('events.lua'),'SkeletonEvents','t',{}))()
for _,name in ipairs(events) do
  if EventDefine[name]==nil then EventDefine[name]=EventDefine:GetEventID(name) end
end
local protocol=assert(load(read('protocol.lua'),'SkeletonProtocol','t',_G))()('WOR_SKEL146_')
local network=mtNetworkManager()
for name,value in pairs(protocol) do
  if name:find('LittleSkeleton',1,true) or name:find('CmdId_Push_BigMap_ActorRefreshInfo',1,true) then
    MTTDProto[name]=value
    if name:sub(1,6)=='CmdId_' then
      local kind=assert(protocol['Cmd'..name:sub(6)])
      network.proto_lookup_id2type[value]=kind;network.proto_lookup_type2id[kind]=value
    end
  end
end
local catalog=assert(load(read('catalog.lua'),'SkeletonCatalog','t',{}))()
local installer=assert(load(read('resource_catalog.lua'),'SkeletonResourceInstaller','t',_G))()(catalog,_G)
local undo={};installer(undo)
local bigmap=mtBigMapMutualManager()
env.mtBigMapMutualManager=function()return bigmap end
env.MTTDProto=setmetatable(protocol,{__index=MTTDProto})
local skeleton=env.require('BigMap/LittleSkeletonMutualManager')
assert(type(skeleton)=='table','Skeleton manager did not initialize')
bigmap.LittleSkeleton=skeleton
env.mtLittleSkeletonExploreData=function()return skeleton end
local blessing=env.require('UI/LittleSkeletonMapRPG/LittleSkeletonExplore_GodBlessingData')
env.mtLittleSkeletonGodBlessingData=function()return blessing end
local uiClasses,uiStacks
for index=1,20 do
  local name,value=debug.getupvalue(RegisterLuaUI,index)
  if name=='UIFormClass' then uiClasses=value end
  if name=='UIStayInWhichStack' then uiStacks=value end
end
assert(uiClasses and uiStacks,'Native UI registration unavailable')
local function register(name)
  local definition=env.require(name)
  assert(type(definition)=='table','Skeleton UI definition must be a table')
  local id=definition:GetID()
  uiClasses[id]=definition
  for _,entry in pairs(registrations) do
    if entry.definition==definition then uiStacks[id]=entry.stack end
  end
  CS.UIDefinesForLua.Register(id,definition:GetFramePrefabName())
  return definition
end
env.ShowUI=function(id,...)
  local name=env.UINames[id]
  if name and name:find('LittleSkeleton',1,true) then
    local module='UI/'..name
    if allowed[module] then register(module) end
  end
  return ShowUI(id,...)
end
register('UI/LittleSkeleton_214/Form_LittleSkeletonMain')
__WOR_SKELETON={status='validation_only',environment=env,manager=skeleton,config=config,register=register}
if entryOnly then
  __WOR_SKELETON.status='entry_only'
  local message=utf8.char(0x63a2,0x7d22,0x5730,0x56fe,0x4fee,0x590d,0x4e2d)
  skeleton.EntryCopy=function()
    local entry=__WOR_SKELETON.entry
    if entry and entry.guide then entry.guide.complete() end
    CS.LuaCallCS.ShowCommonTips(message,g_var.CommonTipsShowTime)
    return false
  end
  assert(load(read('camp-entry.lua'),'SkeletonCampEntry','t',_G))()(__WOR_SKELETON,read)
else
  assert(load(read('map-compat.lua'),'SkeletonMapCompatibility','t',_G))()(__WOR_SKELETON,read)
end
return entryOnly and 'SKELETON_ENTRY_INSTALLED' or 'SKELETON_INSTALLED_VALIDATION_ONLY'
