# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local G = CS.LanguageMgr.GetLanguageValue
local function get(k)
  local ok, v = pcall(function() return G(0, k) end)
  if not ok then return nil end
  local s = tostring(v)
  if s == '******' or s == '' then return nil end
  return s
end
local target = '踏风贯林'
local fields = {'mSkillName','SkillName'}
local ids = {}
for id = 236900, 236999 do ids[#ids+1] = tostring(id) end
ids[#ids+1] = '2369'
local found = {}
for _, f in ipairs(fields) do
  for _, id in ipairs(ids) do
    for lv = 0, 6 do
      for _, k in ipairs({'Skill_'..f..'_'..id..'_'..lv, 'Skill_'..f..'_'..id}) do
        if get(k) == target then found[#found+1] = k end
      end
    end
  end
end
p('found '..#found)
for i = 1, math.min(#found, 20) do p('  '..found[i]) end
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=90)
print('ERR:', err) if err else print(out)
