# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local function nm(id, lv)
  local ok, r = pcall(function() return CData_Skill:GetValue_ByIDAndSkillLevel(id, lv or 1) end)
  if not ok or r == nil then return 'ERR' end
  if r.GetError and r:GetError() then return 'MISSING' end
  return tostring(r.m_mSkillName)
end
-- 随机若干其它英雄的技能（不在 2347/2369 补丁范围内）
local ids = {217401, 210101, 220101, 200101, 231201, 240101, 239401, 236901, 243901, 238001, 242201, 237701}
for _, id in ipairs(ids) do p(id..' => '..nm(id)) end
-- 直接查语言表
for _, id in ipairs({217401, 210101, 240101, 236901, 243901}) do
  local k = 'Skill_mSkillName_'..id..'_1'
  local ok, v = pcall(function() return CS.LanguageMgr.GetLanguageValue(0, k) end)
  p('LANG '..k..' => '..(ok and tostring(v) or 'ERR'))
end
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=40)
print('ERR:', err) if err else print(out)
