# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local G = CS.LanguageMgr.GetLanguageValue
local log = {}
CS.LanguageMgr.GetLanguageValue = function(lang, key, ...)
  log[#log+1] = tostring(key)
  return G(lang, key, ...)
end
-- 触发 2439 全部技能行 + Unit + Awakening 的语言解析
local u = CData_Unit:GetValue_ByID(2439)
local ids = {243901,243902,243903,243904,243905,243906,243907,243908,243909,243910,
             243930,243931,243932,243933,243940,243950,243960,243970,243980,243981,243999}
for _, id in ipairs(ids) do
  for lv = 1, 5 do
    pcall(function() return CData_Skill:GetValue_ByIDAndSkillLevel(id, lv) end)
  end
end
for lv = 1, 5 do pcall(function() return CData_Awakening:GetValue_ByHeroIDAndAwakeningID(2439, lv) end) end
pcall(function() return CData_HeroStory:GetValue_ByID(2439) end)
pcall(function() return CData_HeroInfo:GetValue_ByID(2439) end)
pcall(function() return CData_Item:GetValue_ByItemId(20439) end)
CS.LanguageMgr.GetLanguageValue = G
out[#out+1] = 'KEYS '..#log
for i, k in ipairs(log) do out[#out+1] = i..'\t'..k end
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=60)
if err: print('ERR:', err)
else:
    open(r'D:\Yx\WOR\_docs\keyorder2439.txt','w',encoding='utf-8').write(out)
    print('\n'.join(out.splitlines()[:60]))
