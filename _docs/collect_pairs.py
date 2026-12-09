# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local G = CS.LanguageMgr.GetLanguageValue
local function get(k)
  local ok, v = pcall(function() return G(0, k) end)
  if not ok then return nil end
  local s = tostring(v)
  if s == '******' or s == '' then return nil end
  return s
end
for id = 2000, 2450 do
  local n = get('Unit_mName_'..id)
  local d = get('Unit_mHeroDesignation_'..id)
  if n then out[#out+1] = 'Unit_mName_'..id..'\t'..n end
  if d then out[#out+1] = 'Unit_mHeroDesignation_'..id..'\t'..d end
end
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=90)
if err: print('ERR:', err)
else:
    open(r'D:\Yx\WOR\_docs\unit_keys.txt','w',encoding='utf-8').write(out)
    lines = out.splitlines()
    print('pairs', len(lines))
    print('\n'.join(lines[:12]))
