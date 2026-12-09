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
-- 对 2264（老英雄，肯定有文本）枚举 Unit 名键模板
local units = {2264, 2174, 2101, 2001}
local tmpl = {
 'Unit_mName_%s','Unit_m_mName_%s','Unit_Name_%s','Unit_HeroName_%s',
 'Unit_mHeroName_%s','Unit_m_mHeroName_%s','Unit_mHeroDesignation_%s',
 'Unit_m_mHeroDesignation_%s','Unit_mFeature_%s','Unit_m_mFeature_%s',
}
for _, id in ipairs(units) do
  for _, t in ipairs(tmpl) do
    local k = string.format(t, id)
    local v = try(k)
    if v then p('HIT '..k..' => '..string.sub(v,1,30)) end
  end
end
-- 直接看 CData_Unit 的 2264
local u = CData_Unit:GetValue_ByID(2264)
p('2264 name='..tostring(u.m_mName)..' desig='..tostring(u.m_mHeroDesignation))
local u2 = CData_Unit:GetValue_ByID(2439)
p('2439 name='..tostring(u2.m_mName))
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=40)
print('ERR:', err) if err else print(out)
