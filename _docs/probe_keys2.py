# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local cands = {
 'Skill_mSkillName_2369_1','Skill_mSkillName_23690_1','Skill_mSkillName_236901',
 'Skill_mSkillName_236901_1','Skill_mSkillName_236901_0',
 'Skill_mSkillDesc_236901_1','Skill_mSkillDesc_2369_1',
 'Unit_mName_2369','Unit_mName_236901','Unit_mHeroDesignation_2369',
 'Skill_mSkillName_226401_1','Skill_mSkillName_2264_1',
}
for _, k in ipairs(cands) do
  local ok, v = pcall(function() return CS.LanguageMgr.GetLanguageValue(0, k) end)
  local s = ok and tostring(v) or ('ERR '..tostring(v))
  if #s > 40 then s = string.sub(s,1,40)..'...' end
  p(k..' => '..s)
end
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA)
print('ERR:', err) if err else print(out)
