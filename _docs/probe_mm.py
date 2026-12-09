# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local G = CS.LanguageMgr.GetLanguageValue
local function try(k)
  local ok, v = pcall(function() return G(0, k) end)
  if not ok then return nil end
  local s = tostring(v)
  if s == '******' or s == '' then return nil end
  return s
end
local cands = {
 'Unit_m_mName_2439','Unit_m_mName_2369','Unit_m_mName_2264',
 'Skill_m_mSkillName_243901_1','Skill_m_mSkillName_236901_1','Skill_m_mSkillName_226401_1',
 'Skill_m_mSkillDesc_243901_1','Skill_m_mSkillDesc_236901_1',
 'Awakening_m_mAwakeningDesc_2439_1','Awakening_m_mAwakeningDesc_2369_1',
 'HeroStory_m_mTitle_2439','Unit_m_mHeroDesignation_2439',
}
for _, k in ipairs(cands) do
  local v = try(k)
  if v then
    if #v > 46 then v = string.sub(v,1,46)..'...' end
    p('HIT '..k..' => '..v)
  else
    p('--- '..k)
  end
end
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=40)
print('ERR:', err) if err else print(out)
