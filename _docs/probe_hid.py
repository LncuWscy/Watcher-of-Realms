# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local L = CS.LanguageMgr
-- 1) GetHIDByLanId 是否就是哈希函数
for _, k in ipairs({'Skill_mSkillName_3991894_1','Skill_mSkillName_236901_1','Unit_mName_2369','Unit_mName_2439'}) do
  local ok, v = pcall(function() return L.GetHIDByLanId(k) end)
  p('HID '..k..' => '..(ok and tostring(v) or 'ERR '..tostring(v)))
end
-- 2) 缺失键里有没有 2439 / 2369
local miss = {}
local e = L.GetCachedExLanguageMissingKeys():GetEnumerator()
while e:MoveNext() do miss[#miss+1] = tostring(e.Current) end
p('missing total '..#miss)
local want = {'Unit_mName_2369','Unit_mName_2439','Skill_mSkillName_236901_1','Skill_mSkillName_243901_1',
              'Unit_mName_2380','Unit_mName_2377','Unit_mName_2422','Unit_mName_2347'}
for _, w in ipairs(want) do
  local f = false
  for _, m in ipairs(miss) do if m == w then f = true break end end
  p((f and 'MISSING ' or 'FOUND   ')..w)
end
-- 3) GetStrLanById / GetLanElement 用法
p('GetLanElement(' .. tostring(L.GetHIDByLanId('Skill_mSkillName_236901_1')) .. ') => '..
  tostring(pcall(function() return L.GetLanElement(L.GetHIDByLanId('Skill_mSkillName_236901_1')) end)))
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=60)
print('ERR:', err) if err else print(out)
