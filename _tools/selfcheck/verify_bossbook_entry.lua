-- Run with a Lua 5.3 runtime from the game root. No game instance or save is used.
local tables = {}
local function module(name, value) tables[name] = value; return value end
require = function(name) return assert(tables[name], name) end
local noop = function() end
local oldRoute = function() error('unexpected activity hall route') end
local challenge = module('UI/Form_SuperDungeonEntrance', {_GotoBossRush = oldRoute})
local base = {
  _InitBossRushSchedule = noop, _HandlerMessage_BossRush_GetInit = noop, _ReCalculateTime = noop,
}
local normal = module('GameData/BossRushData', {})
local hard = module('GameData/BossRushHardData', {})
for k,v in pairs(base) do normal[k], hard[k] = v,v end
local npcClass = module('UI/Component/Campsites/Npc/CampsiteNpc', {InitEnd = noop})
local feature = module('UI/Component/Campsites/HeadTop/CampsiteFeature', {_OnClick = function() return 'native click' end})
module('UI/Form_MainCity', {AfterInit = noop, OnActive = noop, OnUpdate = noop})

local opened, requests, lockedTip = 0,0,false
local unlocked, dataOpen = false,true
local timestamp = 1794240000
MTTD = {Function_BossRush = 135}
mtFunctionData = function() return {
  FunctionType = {Base = 1},
  IsUnlock = function(_, id, kind, tip)
    assert(id == 135 and kind == 1)
    if not unlocked then lockedTip = tip end
    return unlocked
  end,
} end
mtTimeData = function() return {GetServerTimeS = function() return timestamp end} end
local function valid() return false end
local schedules, times = {}, {}
for _,id in ipairs({1005,1006,1007,1008,1009,1016,1020,1033,1034,3001,3002,46,47,10001,10003,10004,10005,10006}) do
  schedules[id] = {m_ScheduleID=id, GetError=valid}
  times[id] = {{m_BossID=id+10, GetError=valid}}
end
CData_BossRushActivitySchedule = {
  GetValue_ByScheduleID=function(_,id) return schedules[id] end,
  HasData=function(_,id) return schedules[id]~=nil end,
}
CData_BossRushActivityBossTime = {
  GetValue_ByScheduleID=function(_,id) return times[id] end,
  GetValue_ByScheduleIDAndBossID=function(_,id) return times[id] and times[id][1] end,
  HasData=function(_,id) return times[id]~=nil end,
}
local data = setmetatable({
  IsBossRushFuncOpen=function() return dataOpen end,
  SendMessage_BossRush_GetInit=function() requests=requests+1 end,
  TryToOpenEntry=function() opened=opened+1 end,
  _Reset=function(self)
    self:_InitBossRushSchedule()
    self.bosses={CData_BossRushActivityBossTime:GetValue_ByScheduleID(self.m_iIssueId)[1].m_BossID}
  end,
  GetOpenBossIds=function(self) return self.bosses end,
}, {__index=normal})
mtBossRushData = function() return data end
local vec = setmetatable({}, {__add=function() return {} end})
CS = {UnityEngine={
  Vector3=setmetatable({zero=vec},{__call=function() return vec end}),
  Quaternion={Euler=function() return {} end, identity={}},
  GameObject=function() return {transform={SetParent=noop}} end,
}}
local npcs = {[20114]={m_Transform_Parent={position=vec}}}
local camp = {
  GetNpc=function(_,id) return npcs[id] end,
  m_NpcRoot={Find=noop},
  m_CampsiteType=1,
}

_G.__WOR_BOSSBOOK_ROTATION_CONFIG = {
  anchor=timestamp, periodSeconds=259200, normalBase=2000000, hardBase=3000000,
  normalTemplates={1005,1006}, hardTemplates={10001,10003},
}
dofile('_tools/camp_shortcut_shelf_patch.lua')
dofile('_tools/bossbook_rotation_patch.lua')
local rotation = assert(_G.__WOR_BOSSBOOK_ROTATION)
local campPatch = assert(_G.__WOR_CAMP_SHORTCUT_SHELF)
assert(campPatch.installed, campPatch.error)
assert(campPatch.ensureMage == nil)
assert(challenge:_GotoBossRush()==false and lockedTip and opened==0 and requests==0)
unlocked=true
assert(challenge:_GotoBossRush() and opened==1 and requests==1)
assert(data.m_iIssueId==2000000 and data.bosses[1]==1015)
assert(feature._OnClick({m_Npc=npcs[20114]})=='native click')
assert(feature._OnClick({m_Npc={m_NpcId=900135}})=='native click')
assert(opened==1 and requests==1)
dataOpen=false
assert(challenge:_GotoBossRush()==false and opened==1)
dataOpen=true
timestamp=timestamp+259200
assert(challenge:_GotoBossRush() and opened==2 and requests==2)
assert(data.m_iIssueId==2000001 and data.bosses[1]==1016)
dofile('_tools/bossbook_rotation_patch.lua')
assert(_G.__WOR_BOSSBOOK_ROTATION==rotation)
rotation.rollback()
assert(challenge._GotoBossRush==oldRoute and normal._ReCalculateTime==noop)
print('PASS: native book route, lock, no camp shortcut actor/icon, rollover, rollback')
