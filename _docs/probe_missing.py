# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local ok, v = pcall(function() return CS.LanguageMgr.GetCachedExLanguageMissingKeys() end)
if not ok then p('missingKeys ERR '..tostring(v)) else
  p('type='..type(v))
  local n = 0
  local okc, cnt = pcall(function() return v.Count end)
  p('count='..tostring(okc and cnt or 'n/a'))
  local ok2 = pcall(function()
    local it = 0
    for e in pairs(v) do
      if type(e) == 'string' then n = n + 1; if n <= 40 then p('K '..tostring(e)) end end
    end
  end)
  p('iter1 ok='..tostring(ok2)..' n='..n)
  -- 试 GetEnumerator
  local ok3, e3 = pcall(function() return v:GetEnumerator() end)
  if ok3 and e3 then
    local c = 0
    while e3:MoveNext() do
      c = c + 1
      if c <= 60 then p('E '..tostring(e3.Current)) end
    end
    p('enum total='..c)
  else p('enum ERR '..tostring(e3)) end
end
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=40)
print('ERR:', err) if err else print(out[:4000])
