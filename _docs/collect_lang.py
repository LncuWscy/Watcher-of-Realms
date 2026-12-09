# -*- coding: utf-8 -*-
import sys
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
local n = 0
for id = 2000, 2450 do
  for _, f in ipairs({'mName','mHeroDesignation','mFeature','mGetDesc','mDescribe','mShare'}) do
    local k = 'Unit_'..f..'_'..id
    local v = get(k)
    if v then out[#out+1] = k..'\t'..v; n = n + 1 end
  end
end
for id = 1, 3000 do
  for _, f in ipairs({'mItemName','mItemDesc'}) do
    local k = 'Item_'..f..'_'..id
    local v = get(k)
    if v then out[#out+1] = k..'\t'..v; n = n + 1 end
  end
end
return 'N='..n..'\n'..table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=180)
if err:
    print('ERR:', err)
else:
    open(r'D:\Yx\WOR\_docs\lang_pairs_raw.txt','w',encoding='utf-8').write(out)
    lines = out.splitlines()
    print('lines', len(lines), lines[0] if lines else '')
