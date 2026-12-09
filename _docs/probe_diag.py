# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
p('type CData_Skill = '..type(CData_Skill))
p('type getter = '..type(CData_Skill.GetValue_ByIDAndSkillLevel))
p('tostring getter = '..tostring(CData_Skill.GetValue_ByIDAndSkillLevel))
local g = CData_Skill.GetValue_ByIDAndSkillLevel
if type(g) == 'function' then
  local info = debug.getinfo(g, 'S')
  p('getter source = '..tostring(info and info.source)..' line '..tostring(info and info.linedefined))
end
p('CData_Skill._G? '..tostring(rawget(_G,'CData_Skill')))
p('__WOR_SKELETON = '..tostring(rawget(_G,'__WOR_SKELETON')))
p('__WOR_GLOBAL54 = '..tostring(rawget(_G,'__WOR_GLOBAL54')))
-- 找 GetCommonText
p('GetCommonText type = '..type(GetCommonText))
local ok, v = pcall(function() return GetCommonText('Skill_mSkillName_236901_1') end)
p('GetCommonText(Skill_mSkillName_236901_1) = '..(ok and tostring(v) or 'ERR '..tostring(v)))
local ok2, v2 = pcall(function() return GetCommonText('Skill_mSkillName_243901_1') end)
p('GetCommonText(243901) = '..(ok2 and tostring(v2) or 'ERR '..tostring(v2)))
-- LanguageMgr 有哪些方法
local names = {}
for k,v in pairs(CS.LanguageMgr) do names[#names+1] = tostring(k) end
table.sort(names)
p('LanguageMgr members: '..table.concat(names, ','))
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=40)
print('ERR:', err) if err else print(out)
