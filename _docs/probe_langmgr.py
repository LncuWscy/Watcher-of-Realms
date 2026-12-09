# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local L = CS.LanguageMgr
local ok, t = pcall(function() return typeof(L) end)
p('typeof='..tostring(ok and t or 'ERR'))
if ok and t then
  local ms = t:GetMethods()
  for i = 0, ms.Length - 1 do
    local m = ms[i]
    local ps = m:GetParameters()
    local names = {}
    for j = 0, ps.Length - 1 do names[#names+1] = tostring(ps[j].ParameterType.Name)..' '..tostring(ps[j].Name) end
    p(tostring(m.Name)..'('..table.concat(names, ', ')..') -> '..tostring(m.ReturnType.Name))
  end
end
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=40)
print('ERR:', err) if err else print(out)
