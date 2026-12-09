# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
-- 包装 GetLanguageValue 记录被请求的键
local G = CS.LanguageMgr.GetLanguageValue
local seen = {}
CS.LanguageMgr.GetLanguageValue = function(lang, key, ...)
  local k = tostring(key)
  if not seen[k] then seen[k] = true; out[#out+1] = 'KEY '..k end
  return G(lang, key, ...)
end
local u = CData_Unit:GetValue_ByID(2174)
p('UNIT 2174 name='..tostring(u.m_mName))
local ids = {}
for _, v in ipairs(u.m_HeroSkillLevelupList or {}) do ids[#ids+1] = v end
for _, v in ipairs(u.m_HeroSkillNotLevelupList or {}) do ids[#ids+1] = v end
for _, pair in ipairs(u.m_HeroTalent or {}) do ids[#ids+1] = pair[2] end
for _, id in ipairs(ids) do
  for lv = 1, 5 do
    local ok, r = pcall(function() return CData_Skill:GetValue_ByIDAndSkillLevel(id, lv) end)
    if ok and r and r.GetError and not r:GetError() then
      if lv == 1 then
        p('SKILL '..id..' name='..tostring(r.m_mSkillName))
      end
    end
  end
end
CS.LanguageMgr.GetLanguageValue = G
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=60)
print('ERR:', err) if err else print(out)
