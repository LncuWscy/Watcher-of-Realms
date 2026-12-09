# -*- coding: utf-8 -*-
import sys, os
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local keys = {
  'Unit_Name_2439','Unit_Name_2369','Unit_HeroDesignation_2439',
  'Skill_SkillName_243901_1','Skill_SkillName_236901_1',
  'Skill_SkillDesc_243901_1','Skill_SkillDesc_236901_1',
  'Awakening_AwakeningDesc_2439_1','Awakening_AwakeningDesc_2369_1',
  'HeroStory_Title_2439','HeroStory_Title_2369',
}
for _, k in ipairs(keys) do
  local ok, v = pcall(function() return CS.LanguageMgr.GetLanguageValue(0, k) end)
  local s = ok and tostring(v) or ('ERR '..tostring(v))
  if #s > 60 then s = string.sub(s,1,60)..'...' end
  p(k .. ' => ' .. s)
end
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA)
print('ERR:', err) if err else print(out)
