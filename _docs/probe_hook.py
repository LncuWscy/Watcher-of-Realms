# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local G = CS.LanguageMgr.GetLanguageValue
local seen = {}
CS.LanguageMgr.GetLanguageValue = function(lang, key, ...)
  local k = tostring(key)
  if not seen[k] then seen[k] = true; out[#out+1] = 'KEY '..k end
  return G(lang, key, ...)
end
local u = CData_Unit:GetValue_ByID(2174)
p('UNIT 2174 name='..tostring(u.m_mName))
CS.LanguageMgr.GetLanguageValue = G
local ok, r = pcall(function() return CData_Skill:GetValue_ByIDAndSkillLevel(217401, 1) end)
p('SKILL 217401 name='..tostring(ok and r and r.m_mSkillName))
CS.LanguageMgr.GetLanguageValue = function(lang, key, ...)
  local k = tostring(key)
  if not seen[k] then seen[k] = true; out[#out+1] = 'KEY2 '..k end
  return G(lang, key, ...)
end
local ok2, r2 = pcall(function() return CData_Skill:GetValue_ByIDAndSkillLevel(217401, 1) end)
p('SKILL2 name='..tostring(ok2 and r2 and r2.m_mSkillName))
CS.LanguageMgr.GetLanguageValue = G
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=40)
print('ERR:', err) if err else print(out)
