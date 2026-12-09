# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local G = CS.LanguageMgr.GetLanguageValue
local function t(k)
  local ok, v = pcall(function() return G(0, k) end)
  local s = ok and tostring(v) or 'ERR'
  if s == '******' then s = '<MISSING>' end
  if #s > 40 then s = string.sub(s,1,40)..'...' end
  p(k..' => '..s)
end
t('Unit_Name_2264'); t('Unit_mName_2264')
t('Skill_SkillName_217401_1'); t('Skill_mSkillName_217401_1')
t('Skill_SkillName_236903_1'); t('Skill_mSkillName_236903_1')
t('Skill_SkillDesc_236903_1'); t('Unit_Name_2369')
t('Awakening_AwakeningDesc_2369_1'); t('HeroStory_Title_2369')
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=40)
print('ERR:', err) if err else print(out)
